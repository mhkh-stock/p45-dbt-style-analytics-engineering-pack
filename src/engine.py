#!/usr/bin/env python3
"""A small dbt-style analytics engine on SQLite (P45).

IMPORTANT, stated plainly: real dbt is NOT installed or run here.
This module reimplements dbt's core concepts -- source()/ref() lineage
parsed from the model SQL files, a model DAG built from those refs,
materializations (view / table / incremental merge on a unique key),
schema tests declared in YAML (unique, not_null, relationships,
accepted_values), singular tests as SQL files, source freshness, and
docs generated from the YAML config -- so the method can be shown and
verified end to end on SAMPLE data. On a client warehouse the same
models, tests and docs move to real dbt with only the connection and
the Jinja config blocks changed.
"""
import re
import sqlite3
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REF_RE = re.compile(r"\{\{\s*ref\(\s*'([^']+)'\s*\)\s*\}\}")
SOURCE_RE = re.compile(
    r"\{\{\s*source\(\s*'([^']+)'\s*,\s*'([^']+)'\s*\)\s*\}\}")
CONFIG_RE = re.compile(r"--\s*config\(([^)]*)\)")


def parse_config(sql):
    """-- config(materialized='incremental', unique_key='order_id')"""
    m = CONFIG_RE.search(sql)
    cfg = {"materialized": "view"}
    if m:
        for key, val in re.findall(r"(\w+)\s*=\s*'([^']*)'", m.group(1)):
            cfg[key] = val
    return cfg


def discover_models():
    """Every .sql under models/, with refs/sources parsed from the file."""
    models = {}
    for path in sorted((ROOT / "models").rglob("*.sql")):
        sql = path.read_text()
        name = path.stem
        models[name] = {
            "name": name,
            "layer": path.parent.name,
            "path": str(path.relative_to(ROOT)),
            "sql": sql,
            "config": parse_config(sql),
            "refs": REF_RE.findall(sql),
            "sources": [f"{a}.{b}" for a, b in SOURCE_RE.findall(sql)],
        }
    return models


def compile_sql(model):
    """Replace ref()/source() with real relation names (dbt's compile)."""
    sql = SOURCE_RE.sub(lambda m: f"raw_{m.group(2)}", model["sql"])
    sql = REF_RE.sub(lambda m: m.group(1), sql)
    return sql.strip().rstrip(";")


def dag_edges(models):
    edges = []
    for m in models.values():
        for src in m["sources"]:
            edges.append((src, m["name"]))
        for ref in m["refs"]:
            edges.append((ref, m["name"]))
    return sorted(edges)


def topo_sort(models):
    """Kahn's algorithm over ref() edges; raises on a cycle."""
    indegree = {n: 0 for n in models}
    children = {n: [] for n in models}
    for m in models.values():
        for ref in m["refs"]:
            if ref not in models:
                raise ValueError(f"{m['name']} refs unknown model {ref}")
            children[ref].append(m["name"])
            indegree[m["name"]] += 1
    ready = sorted(n for n, d in indegree.items() if d == 0)
    order = []
    while ready:
        n = ready.pop(0)
        order.append(n)
        for c in sorted(children[n]):
            indegree[c] -= 1
            if indegree[c] == 0:
                ready.append(c)
        ready.sort()
    if len(order) != len(models):
        raise ValueError("model DAG has a cycle")
    return order


def load_yaml(name):
    return yaml.safe_load((ROOT / "models" / name).read_text())


def build_model(conn, model):
    """Materialize one model. Returns rows in the relation afterwards."""
    name, mat = model["name"], model["config"]["materialized"]
    sql = compile_sql(model)
    existing = conn.execute(
        "SELECT type FROM sqlite_master WHERE name = ?", (name,)).fetchone()
    if existing:
        conn.execute(f"DROP {existing[0].upper()} IF EXISTS {name}")
    if mat == "view":
        conn.execute(f"CREATE VIEW {name} AS {sql}")
    elif mat in ("table", "incremental"):
        # first incremental run = full build, like dbt
        conn.execute(f"CREATE TABLE {name} AS {sql}")
    else:
        raise ValueError(f"unknown materialization {mat}")
    conn.commit()
    return conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0]


def run_incremental(conn, model):
    """Merge only rows newer than the target's updated_at watermark.

    Delete + insert on the unique key (dbt's delete+insert strategy):
    a late correction replaces its old row, and re-running the same
    batch inserts 0 rows (idempotent). Returns (merged, total).
    """
    name = model["name"]
    key = model["config"]["unique_key"]
    watermark = conn.execute(
        f"SELECT max(updated_at) FROM {name}").fetchone()[0]
    sql = compile_sql(model)
    staged = f"_inc_{name}"
    conn.execute(f"DROP TABLE IF EXISTS {staged}")
    conn.execute(
        f"CREATE TEMP TABLE {staged} AS SELECT * FROM ({sql}) "
        f"WHERE updated_at > ?", (watermark,))
    merged = conn.execute(f"SELECT count(*) FROM {staged}").fetchone()[0]
    conn.execute(
        f"DELETE FROM {name} WHERE {key} IN (SELECT {key} FROM {staged})")
    conn.execute(f"INSERT INTO {name} SELECT * FROM {staged}")
    conn.execute(f"DROP TABLE {staged}")
    conn.commit()
    total = conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
    return merged, total, watermark


# ---------------------------------------------------------------- tests
def _count(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()[0]


def schema_tests(conn):
    """Compile every YAML-declared test to SQL and run it."""
    results = []
    for model in load_yaml("schema.yml")["models"]:
        for col in model.get("columns", []):
            for test in col.get("tests", []):
                if isinstance(test, str):
                    kind, opts = test, {}
                else:
                    kind, opts = next(iter(test.items()))
                severity = opts.get("severity", "error")
                m, c = model["name"], col["name"]
                if kind == "unique":
                    n = _count(conn, f"SELECT count(*) FROM (SELECT {c} "
                               f"FROM {m} GROUP BY {c} HAVING count(*) > 1)")
                    detail = "duplicate key values"
                elif kind == "not_null":
                    n = _count(conn, f"SELECT count(*) FROM {m} "
                               f"WHERE {c} IS NULL")
                    detail = "null values"
                elif kind == "accepted_values":
                    vals = opts["values"]
                    ph = ",".join("?" * len(vals))
                    n = _count(conn, f"SELECT count(*) FROM {m} WHERE {c} "
                               f"NOT IN ({ph})", vals)
                    detail = f"values outside {vals}"
                elif kind == "relationships":
                    n = _count(
                        conn,
                        f"SELECT count(*) FROM {m} child LEFT JOIN "
                        f"{opts['to']} parent ON parent.{opts['field']} = "
                        f"child.{c} WHERE child.{c} IS NOT NULL AND "
                        f"parent.{opts['field']} IS NULL")
                    detail = f"orphans vs {opts['to']}.{opts['field']}"
                else:
                    raise ValueError(f"unknown test {kind}")
                results.append({
                    "test": f"{kind}_{m}_{c}", "type": kind, "model": m,
                    "column": c, "severity": severity, "failures": n,
                    "status": ("PASS" if n == 0 else
                               "WARN" if severity == "warn" else "FAIL"),
                    "detail": detail,
                })
    return results


def singular_tests(conn, models):
    """tests/*.sql: each returns the failing rows; severity in header."""
    results = []
    for path in sorted((ROOT / "tests").glob("*.sql")):
        sql = path.read_text()
        sev = re.search(r"--\s*severity:\s*(\w+)", sql)
        severity = sev.group(1) if sev else "error"
        compiled = REF_RE.sub(lambda m: m.group(1), sql).strip().rstrip(";")
        n = _count(conn, f"SELECT count(*) FROM ({compiled})")
        results.append({
            "test": path.stem, "type": "singular",
            "model": REF_RE.findall(sql)[0], "column": "-",
            "severity": severity, "failures": n,
            "status": ("PASS" if n == 0 else
                       "WARN" if severity == "warn" else "FAIL"),
            "detail": f"rows returned by tests/{path.name}",
        })
    return results


def freshness(conn):
    """Age of each source's max(_loaded_at) vs its warn/error limits."""
    cfg = load_yaml("sources.yml")
    ref = cfg["reference_now"]
    out = []
    for source in cfg["sources"]:
        for t in source["tables"]:
            newest = conn.execute(
                f"SELECT max({t['loaded_at_field']}) FROM raw_{t['name']}"
            ).fetchone()[0]
            age_h = conn.execute(
                "SELECT (julianday(?) - julianday(?)) * 24",
                (ref, newest)).fetchone()[0]
            warn = t["freshness"]["warn_after_hours"]
            error = t["freshness"]["error_after_hours"]
            status = ("PASS" if age_h <= warn else
                      "WARN" if age_h <= error else "FAIL")
            out.append({
                "source": f"{source['name']}.{t['name']}",
                "newest_loaded_at": newest, "age_hours": round(age_h, 1),
                "warn_after_hours": warn, "error_after_hours": error,
                "status": status,
            })
    return out
