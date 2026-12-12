#!/usr/bin/env python3
"""Run the dbt-style project end to end on SQLite (P45).

Phases, mirroring how the project would run in real dbt:
  1. Load the initial raw sources; build all 11 models in DAG order
     (fct_orders' first incremental run is a full build).
  2. Land batch 2 in raw (new orders/items/payments + 1 correction);
     rebuild the table models upstream/downstream and merge only the
     new/changed rows into fct_orders.
  3. Re-run the incremental merge unchanged: 0 rows (idempotent).
  4. Run every schema + singular test, check source freshness, and
     generate the docs catalogue from the YAML config.

Outputs: data/processed/analytics.db, outputs/run_log.json,
outputs/test_results_SAMPLE.csv, outputs/freshness_SAMPLE.csv,
outputs/lineage_edges_SAMPLE.csv, outputs/model_catalogue_SAMPLE.csv
+ .json, outputs/model_docs_SAMPLE.md
"""
import csv
import json
import sqlite3
from pathlib import Path

import engine

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "outputs"
DB = ROOT / "data" / "processed" / "analytics.db"

SOURCES = ["orders", "order_items", "payments", "customers", "products"]


def load_csv(conn, table, filename, replace=True):
    with open(RAW / filename, newline="") as f:
        rows = list(csv.DictReader(f))
    cols = list(rows[0].keys())
    if replace:
        conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.execute(f"CREATE TABLE {table} ({', '.join(cols)})")
    conn.executemany(
        f"INSERT INTO {table} VALUES ({','.join('?' * len(cols))})",
        [[r[c] for c in cols] for r in rows])
    conn.commit()
    return len(rows)


def main():
    OUT.mkdir(exist_ok=True)
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()
    conn = sqlite3.connect(DB)
    models = engine.discover_models()
    order = engine.topo_sort(models)
    log = {"build_order": order, "phases": []}

    # Phase 1: initial load + full build in DAG order
    loaded = {s: load_csv(conn, f"raw_{s}", f"{s}_SAMPLE.csv")
              for s in SOURCES}
    built = {}
    for name in order:
        built[name] = engine.build_model(conn, models[name])
    log["phases"].append({"phase": "1_initial_build", "raw_rows": loaded,
                          "model_rows": built})
    print(f"phase 1: built {len(order)} models in DAG order; "
          f"fct_orders={built['fct_orders']} rows")

    # Phase 2: batch 2 lands; incremental merge into fct_orders
    batch = {s: load_csv(conn, f"raw_{s}", f"{s}_batch2_SAMPLE.csv",
                         replace=False)
             for s in ("orders", "order_items", "payments")}
    # table models that feed / follow the fact are rebuilt, as dbt would
    for name in ("int_order_totals",):
        engine.build_model(conn, models[name])
    merged, total, watermark = engine.run_incremental(
        conn, models["fct_orders"])
    for name in ("dim_customers", "dim_products", "fct_daily_revenue"):
        engine.build_model(conn, models[name])
    log["phases"].append({
        "phase": "2_incremental_batch2", "batch2_rows": batch,
        "watermark_updated_at": watermark,
        "fct_orders_rows_merged": merged, "fct_orders_rows_total": total})
    print(f"phase 2: batch2 landed; merged {merged} rows into fct_orders "
          f"(watermark {watermark}); total {total}")

    # Phase 3: same merge again -- must be a no-op
    merged2, total2, _ = engine.run_incremental(conn, models["fct_orders"])
    log["phases"].append({"phase": "3_idempotent_rerun",
                          "fct_orders_rows_merged": merged2,
                          "fct_orders_rows_total": total2})
    print(f"phase 3: idempotent re-run merged {merged2} rows")

    # Phase 4: tests, freshness, docs catalogue
    tests = engine.schema_tests(conn) + engine.singular_tests(conn, models)
    fresh = engine.freshness(conn)
    edges = engine.dag_edges(models)
    log["tests"] = tests
    log["freshness"] = fresh
    log["edges"] = [list(e) for e in edges]
    log["model_rows_final"] = {
        n: conn.execute(f"SELECT count(*) FROM {n}").fetchone()[0]
        for n in order}

    with open(OUT / "test_results_SAMPLE.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(tests[0].keys()))
        w.writeheader(); w.writerows(tests)
    with open(OUT / "freshness_SAMPLE.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(fresh[0].keys()))
        w.writeheader(); w.writerows(fresh)
    with open(OUT / "lineage_edges_SAMPLE.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["from_node", "to_model"])
        w.writerows(edges)

    # Docs catalogue generated from YAML + the built relations
    schema = {m["name"]: m for m in engine.load_yaml("schema.yml")["models"]}
    catalogue = []
    for name in order:
        m, doc = models[name], schema.get(name, {})
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({name})")]
        if not cols:  # view
            cols = [d[0] for d in conn.execute(
                f"SELECT * FROM {name} LIMIT 0").description]
        col_docs = {c["name"]: c.get("description", "")
                    for c in doc.get("columns", [])}
        catalogue.append({
            "model": name, "layer": m["layer"],
            "materialization": m["config"]["materialized"],
            "description": doc.get("description", ""),
            "depends_on": ", ".join(m["sources"] + m["refs"]),
            "columns": "; ".join(
                f"{c} ({col_docs[c]})" if col_docs.get(c) else c
                for c in cols),
            "column_count": len(cols),
            "tests": sum(1 for t in tests if t["model"] == name),
            "rows": log["model_rows_final"][name],
            "sql_file": m["path"],
        })
    with open(OUT / "model_catalogue_SAMPLE.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(catalogue[0].keys()))
        w.writeheader(); w.writerows(catalogue)
    (OUT / "model_catalogue_SAMPLE.json").write_text(
        json.dumps(catalogue, indent=2))

    lines = ["# Model docs (generated from models/schema.yml)", "",
             "Generated by `src/run_models.py` -- edit the YAML, not this "
             "file.", ""]
    for c in catalogue:
        lines += [f"## {c['model']} ({c['layer']}, {c['materialization']}, "
                  f"{c['rows']} rows, {c['tests']} tests)", "",
                  c["description"], "",
                  f"Depends on: {c['depends_on']}", "",
                  f"Columns: {c['columns']}", ""]
    (OUT / "model_docs_SAMPLE.md").write_text("\n".join(lines))

    (OUT / "run_log.json").write_text(json.dumps(log, indent=2))
    by_status = {}
    for t in tests:
        by_status[t["status"]] = by_status.get(t["status"], 0) + 1
    print(f"phase 4: {len(tests)} tests {by_status}; freshness "
          f"{[(f['source'], f['status']) for f in fresh]}")
    print("wrote outputs/run_log.json + test/freshness/lineage/catalogue")
    conn.close()


if __name__ == "__main__":
    main()
