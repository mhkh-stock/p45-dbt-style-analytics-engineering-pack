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
import os
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import engine

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "outputs"
DB = ROOT / "data" / "processed" / "analytics.db"

SOURCES = ["orders", "order_items", "payments", "customers", "products"]

# The raw shape each source must land in. A client file with a missing,
# extra or renamed column fails cleanly here instead of scrambling
# values into the wrong columns downstream; column ORDER may differ.
EXPECTED_COLUMNS = {
    "orders": ["order_id", "customer_id", "order_date", "status",
               "channel", "discount_pct", "updated_at", "_loaded_at"],
    "order_items": ["item_id", "order_id", "product_id", "qty",
                    "unit_price_pkr", "_loaded_at"],
    "payments": ["payment_id", "order_id", "method", "amount_pkr",
                 "paid_at", "_loaded_at"],
    "customers": ["customer_id", "customer_name", "city", "segment",
                  "signed_up_on", "_loaded_at"],
    "products": ["product_id", "product_name", "category",
                 "unit_cost_pkr", "list_price_pkr", "_loaded_at"],
}
INT_FIELDS = {"order_id", "customer_id", "item_id", "product_id",
              "qty", "unit_price_pkr", "payment_id", "amount_pkr",
              "unit_cost_pkr", "list_price_pkr"}
DATE_FIELDS = {"order_date", "signed_up_on"}
TIMESTAMP_FIELDS = {"updated_at", "_loaded_at", "paid_at"}


def read_source_csv(filename, source):
    """Read + validate one raw CSV; clean FAIL, never a traceback.

    Numeric/date fields are checked here because SQLite CAST is
    silent: cast('abc' as integer) is 0 and date('2026-13-45') is
    NULL, so bad values would otherwise zero money or drop dates
    while every schema test still passed. A header-only file is a
    valid empty load (0 rows).
    """
    path = RAW / filename
    if not path.exists():
        raise ValueError(f"missing input file data/raw/{filename}")
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        rows = list(reader)
    expected = EXPECTED_COLUMNS[source]
    if sorted(header) != sorted(expected):
        raise ValueError(
            f"data/raw/{filename} columns {header} do not match the "
            f"expected {source} shape {expected}")
    for i, row in enumerate(rows, 2):
        if None in row or any(v is None for v in row.values()):
            raise ValueError(
                f"data/raw/{filename} line {i}: wrong number of fields")
        for field, value in row.items():
            value = value.strip()
            try:
                if field in INT_FIELDS:
                    int(value)
                elif field == "discount_pct":
                    float(value)
                elif field in DATE_FIELDS:
                    date.fromisoformat(value)
                elif field in TIMESTAMP_FIELDS:
                    datetime.fromisoformat(value)
            except ValueError:
                raise ValueError(
                    f"data/raw/{filename} line {i}: {field}={value!r} "
                    "is not a valid value") from None
    return rows


def load_csv(conn, table, filename, source, replace=True):
    rows = read_source_csv(filename, source)
    cols = EXPECTED_COLUMNS[source]
    if replace:
        conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.execute(f"CREATE TABLE {table} ({', '.join(cols)})")
    # insert BY COLUMN NAME: a batch file whose columns arrive in a
    # different order must land in the right columns, not scramble
    conn.executemany(
        f"INSERT INTO {table} ({', '.join(cols)}) "
        f"VALUES ({','.join('?' * len(cols))})",
        [[r[c] for c in cols] for r in rows])
    conn.commit()
    return len(rows)


def main():
    OUT.mkdir(exist_ok=True)
    DB.parent.mkdir(parents=True, exist_ok=True)
    # validate every input BEFORE touching the built database, and
    # build into a temp file swapped in only on success: a bad or
    # missing batch file must never destroy the last good database
    for source in SOURCES:
        read_source_csv(f"{source}_SAMPLE.csv", source)
    for source in ("orders", "order_items", "payments"):
        read_source_csv(f"{source}_batch2_SAMPLE.csv", source)
    tmp_db = DB.with_suffix(".db.tmp")
    if tmp_db.exists():
        tmp_db.unlink()
    conn = sqlite3.connect(tmp_db)
    models = engine.discover_models()
    order = engine.topo_sort(models)
    log = {"build_order": order, "phases": []}

    # Phase 1: initial load + full build in DAG order
    loaded = {s: load_csv(conn, f"raw_{s}", f"{s}_SAMPLE.csv", s)
              for s in SOURCES}
    initial_order_ids = {r[0] for r in conn.execute(
        "SELECT cast(order_id as integer) FROM raw_orders")}
    built = {}
    for name in order:
        built[name] = engine.build_model(conn, models[name])
    log["phases"].append({"phase": "1_initial_build", "raw_rows": loaded,
                          "model_rows": built})
    print(f"phase 1: built {len(order)} models in DAG order; "
          f"fct_orders={built['fct_orders']} rows")

    # Phase 2: batch 2 lands; incremental merge into fct_orders
    batch = {s: load_csv(conn, f"raw_{s}", f"{s}_batch2_SAMPLE.csv", s,
                         replace=False)
             for s in ("orders", "order_items", "payments")}
    batch2_order_ids = [int(r["order_id"]) for r in
                        read_source_csv("orders_batch2_SAMPLE.csv",
                                        "orders")]
    batch2_corrections = sum(1 for oid in batch2_order_ids
                             if oid in initial_order_ids)
    # table models that feed / follow the fact are rebuilt, as dbt would
    for name in ("int_order_totals",):
        engine.build_model(conn, models[name])
    merged, total, watermark, deleted = engine.run_incremental(
        conn, models["fct_orders"])
    for name in ("dim_customers", "dim_products", "fct_daily_revenue"):
        engine.build_model(conn, models[name])
    log["phases"].append({
        "phase": "2_incremental_batch2", "batch2_rows": batch,
        "batch2_new_orders": len(batch2_order_ids) - batch2_corrections,
        "batch2_corrections": batch2_corrections,
        "watermark_updated_at": watermark,
        "fct_orders_rows_merged": merged,
        "fct_orders_rows_deleted": deleted,
        "fct_orders_rows_total": total})
    print(f"phase 2: batch2 landed; merged {merged} rows into fct_orders "
          f"(watermark {watermark}); total {total}")

    # Phase 3: same merge again -- must be a no-op
    merged2, total2, _, deleted2 = engine.run_incremental(
        conn, models["fct_orders"])
    log["phases"].append({"phase": "3_idempotent_rerun",
                          "fct_orders_rows_merged": merged2,
                          "fct_orders_rows_deleted": deleted2,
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
    os.replace(tmp_db, DB)  # swap in only after a fully good build


if __name__ == "__main__":
    try:
        main()
    except (ValueError, sqlite3.Error) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        raise SystemExit(1) from None
