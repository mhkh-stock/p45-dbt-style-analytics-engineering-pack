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
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
# ref()/source() with single OR double quotes, as dbt allows both.
REF_RE = re.compile(
    r"\{\{\s*ref\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}")
SOURCE_RE = re.compile(
    r"\{\{\s*source\(\s*['\"]([^'\"]+)['\"]\s*,"
    r"\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}")
CONFIG_RE = re.compile(r"--\s*config\(([^)]*)\)")
COMMENT_RE = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)


def parse_config(sql):
    """-- config(materialized='incremental', unique_key='order_id')"""
    m = CONFIG_RE.search(sql)
    cfg = {"materialized": "view"}
    if m:
        for key, val in re.findall(
                r"(\w+)\s*=\s*['\"]([^'\"]*)['\"]", m.group(1)):
            cfg[key] = val
    if cfg["materialized"] not in ("view", "table", "incremental"):
        raise ValueError(
            f"unknown materialization {cfg['materialized']!r} "
            "(expected view, table or incremental)")
    if cfg["materialized"] == "incremental" and not cfg.get("unique_key"):
        raise ValueError("incremental model needs unique_key in config")
    return cfg


def _code_only(sql):
    """SQL with comments removed, for lineage parsing only.

    A ref() mentioned in a comment is documentation, not a dependency;
    parsing it would invent a DAG edge (or fail on an unknown model).
    """
    return COMMENT_RE.sub("", sql)


def _dedupe(items):
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def discover_models():
    """Every .sql under models/, with refs/sources parsed from the file."""
    models = {}
    for path in sorted((ROOT / "models").rglob("*.sql")):
        sql = path.read_text()
        name = path.stem
        if name in models:
            raise ValueError(
                f"duplicate model name {name}: {models[name]['path']} "
                f"and {path.relative_to(ROOT)}")
        code = _code_only(sql)
        models[name] = {
            "name": name,
            "layer": path.parent.name,
            "path": str(path.relative_to(ROOT)),
            "sql": sql,
            "config": parse_config(sql),
            # a model may ref() the same upstream twice (self-join);
            # that is one DAG edge, not two
            "refs": _dedupe(REF_RE.findall(code)),
            "sources": _dedupe(
                [f"{a}.{b}" for a, b in SOURCE_RE.findall(code)]),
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
    """Merge new/changed rows into the target on the unique key.

    Change detection, not watermark-only: a row is merged when its key
    is new OR any column differs from the row already in the target.
    A watermark-only merge (updated_at > max already loaded) silently
    loses a correction whose updated_at equals the watermark (same
    second) or lands out of order with an older updated_at, and merges
    nothing at all into an empty target (max is NULL). Comparing rows
    catches all three, keys deleted upstream are removed, and
    re-running the same batch still merges 0 rows (idempotent), so a
    retried pipeline cannot double-count revenue. The updated_at
    watermark is still reported for the run log.
    Returns (merged, total, watermark, deleted).
    """
    name = model["name"]
    key = model["config"]["unique_key"]
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({name})")]
    if not cols:
        raise ValueError(f"incremental target {name} does not exist yet")
    if key not in cols:
        raise ValueError(f"unique_key {key} is not a column of {name}")
    watermark = None
    if "updated_at" in cols:
        watermark = conn.execute(
            f"SELECT max(updated_at) FROM {name}").fetchone()[0]
    sql = compile_sql(model)
    staged = f"_inc_{name}"
    conn.execute(f"DROP TABLE IF EXISTS {staged}")
    conn.execute(f"CREATE TEMP TABLE {staged} AS {sql}")
    staged_cols = [r[1] for r in
                   conn.execute(f"PRAGMA table_info({staged})")]
    if staged_cols != cols:
        conn.execute(f"DROP TABLE {staged}")
        raise ValueError(
            f"{name} model columns {staged_cols} do not match the "
            f"existing table {cols}; full-refresh the model instead")
    dup = conn.execute(
        f"SELECT count(*) FROM (SELECT {key} FROM {staged} "
        f"GROUP BY {key} HAVING count(*) > 1)").fetchone()[0]
    if dup:
        conn.execute(f"DROP TABLE {staged}")
        raise ValueError(
            f"{name} model returns {dup} duplicate {key} value(s); "
            "fix the model before merging")
    same = " AND ".join(f"t.{c} IS s.{c}" for c in cols)
    changed = f"_inc_changed_{name}"
    conn.execute(f"DROP TABLE IF EXISTS {changed}")
    conn.execute(
        f"CREATE TEMP TABLE {changed} AS SELECT s.* FROM {staged} s "
        f"WHERE NOT EXISTS (SELECT 1 FROM {name} t WHERE {same})")
    merged = conn.execute(f"SELECT count(*) FROM {changed}").fetchone()[0]
    deleted = conn.execute(
        f"SELECT count(*) FROM {name} WHERE {key} NOT IN "
        f"(SELECT {key} FROM {staged})").fetchone()[0]
    conn.execute(
        f"DELETE FROM {name} WHERE {key} IN (SELECT {key} FROM {changed}) "
        f"OR {key} NOT IN (SELECT {key} FROM {staged})")
    conn.execute(f"INSERT INTO {name} SELECT * FROM {changed}")
    conn.execute(f"DROP TABLE {changed}")
    conn.execute(f"DROP TABLE {staged}")
    conn.commit()
    total = conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
    return merged, total, watermark, deleted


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
                if not isinstance(opts, dict):
                    raise ValueError(
                        f"test {kind} on {model['name']}.{col['name']} "
                        "needs a mapping of options")
                severity = opts.get("severity", "error")
                if severity not in ("error", "warn"):
                    raise ValueError(
                        f"test {kind} on {model['name']}.{col['name']} "
                        f"has severity {severity!r}; expected error/warn")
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
                    vals = opts.get("values")
                    if not vals:
                        raise ValueError(
                            f"accepted_values on {m}.{c} needs values")
                    ph = ",".join("?" * len(vals))
                    n = _count(conn, f"SELECT count(*) FROM {m} WHERE {c} "
                               f"NOT IN ({ph})", vals)
                    detail = f"values outside {vals}"
                elif kind == "relationships":
                    if not opts.get("to") or not opts.get("field"):
                        raise ValueError(
                            f"relationships on {m}.{c} needs to/field")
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
        if severity not in ("error", "warn"):
            raise ValueError(
                f"tests/{path.name} severity {severity!r}; "
                "expected error/warn")
        code = _code_only(sql)
        compiled = SOURCE_RE.sub(lambda m: f"raw_{m.group(2)}", sql)
        compiled = REF_RE.sub(lambda m: m.group(1), compiled)
        compiled = compiled.strip().rstrip(";")
        n = _count(conn, f"SELECT count(*) FROM ({compiled})")
        refs = REF_RE.findall(code)
        results.append({
            "test": path.stem, "type": "singular",
            "model": refs[0] if refs else "-", "column": "-",
            "severity": severity, "failures": n,
            "status": ("PASS" if n == 0 else
                       "WARN" if severity == "warn" else "FAIL"),
            "detail": f"rows returned by tests/{path.name}",
        })
    return results


def freshness(conn):
    """Age of each source's max(_loaded_at) vs its warn/error limits.

    An empty source (no rows, or every _loaded_at null) is a FAIL, not
    a crash; a newest load in the future is a FAIL too (clock skew or
    a bad load stamp must not read as fresh). Without reference_now in
    sources.yml the current time is used, as in a live project; the
    SAMPLE pins reference_now so its ages are reproducible.
    """
    cfg = load_yaml("sources.yml")
    ref = cfg.get("reference_now") or datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S")
    out = []
    for source in cfg["sources"]:
        for t in source["tables"]:
            fresh_cfg = t.get("freshness") or {}
            warn = fresh_cfg.get("warn_after_hours")
            error = fresh_cfg.get("error_after_hours")
            if warn is None or error is None:
                raise ValueError(
                    f"source {source['name']}.{t['name']} needs "
                    "freshness warn_after_hours/error_after_hours")
            newest = conn.execute(
                f"SELECT max({t['loaded_at_field']}) FROM raw_{t['name']}"
            ).fetchone()[0]
            if newest is None:
                age_h, status = None, "FAIL"
            else:
                age_h = conn.execute(
                    "SELECT (julianday(?) - julianday(?)) * 24",
                    (ref, newest)).fetchone()[0]
                if age_h is None:
                    raise ValueError(
                        f"source {source['name']}.{t['name']} "
                        f"{t['loaded_at_field']} value {newest!r} is "
                        "not a timestamp")
                status = ("FAIL" if age_h < 0 else
                          "PASS" if age_h <= warn else
                          "WARN" if age_h <= error else "FAIL")
                age_h = round(age_h, 1)
            out.append({
                "source": f"{source['name']}.{t['name']}",
                "newest_loaded_at": newest, "age_hours": age_h,
                "warn_after_hours": warn, "error_after_hours": error,
                "status": status,
            })
    return out
