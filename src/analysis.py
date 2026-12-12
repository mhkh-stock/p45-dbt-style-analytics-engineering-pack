#!/usr/bin/env python3
"""Headline numbers -> outputs/dbt_summary.json (single source).

Every other deliverable (workbook, PDF, charts, README numbers) reads
this file; nothing is typed twice. Revenue is completed orders only.
"""
import csv
import json
import sqlite3
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "analytics.db"
OUT = ROOT / "outputs"


def q1(conn, sql):
    return conn.execute(sql).fetchone()[0]


def main():
    conn = sqlite3.connect(DB)
    log = json.loads((OUT / "run_log.json").read_text())
    tests = log["tests"]
    by_status = {s: sum(1 for t in tests if t["status"] == s)
                 for s in ("PASS", "WARN", "FAIL")}
    by_type = {}
    for t in tests:
        by_type[t["type"]] = by_type.get(t["type"], 0) + 1
    fresh = log["freshness"]
    # period, layer counts and source count are computed from the
    # built warehouse/catalogue, never typed: client-shaped data with
    # different months or an extra model must move these numbers
    first_day, last_day = conn.execute(
        "SELECT min(order_date), max(order_date) FROM fct_orders"
    ).fetchone()
    if first_day and last_day:
        span = (date.fromisoformat(last_day)
                - date.fromisoformat(first_day)).days + 1
        period = f"{first_day} to {last_day} ({span} days)"
    else:
        period = "no orders"
    with open(OUT / "model_catalogue_SAMPLE.csv", newline="") as f:
        catalogue = list(csv.DictReader(f))
    by_layer = {}
    for row in catalogue:
        by_layer[row["layer"]] = by_layer.get(row["layer"], 0) + 1
    summary = {
        "business": "Mehran Fresh Foods, Hyderabad (fictional, SAMPLE)",
        "period": period,
        "period_start": first_day,
        "period_end": last_day,
        "reference_now": "2026-11-30 08:00:00",
        "honesty": "dbt concepts reimplemented on SQLite; real dbt was "
                   "NOT installed or run",
        "sources": len({e[0] for e in log["edges"]
                        if e[0].startswith("raw.")}),
        "models": len(log["build_order"]),
        "models_by_layer": by_layer,
        "dag_edges": len(log["edges"]),
        "build_order": log["build_order"],
        "raw_rows_final": {s: q1(conn, f"SELECT count(*) FROM raw_{s}")
                           for s in ("orders", "order_items", "payments",
                                     "customers", "products")},
        "model_rows_final": log["model_rows_final"],
        "incremental": {
            "initial_fct_orders_rows":
                log["phases"][0]["model_rows"]["fct_orders"],
            "batch2_order_rows": log["phases"][1]["batch2_rows"]["orders"],
            "batch2_new_orders":
                log["phases"][1].get("batch2_new_orders"),
            "batch2_corrections":
                log["phases"][1].get("batch2_corrections"),
            "rows_deleted": log["phases"][1].get(
                "fct_orders_rows_deleted", 0),
            "rows_merged": log["phases"][1]["fct_orders_rows_merged"],
            "rows_total_after_merge":
                log["phases"][1]["fct_orders_rows_total"],
            "rerun_rows_merged": log["phases"][2]["fct_orders_rows_merged"],
            "watermark_updated_at":
                log["phases"][1]["watermark_updated_at"],
        },
        "tests_total": len(tests),
        "tests_by_status": by_status,
        "tests_by_type": by_type,
        "test_failures": [t for t in tests if t["status"] != "PASS"],
        "freshness": fresh,
        "freshness_by_status": {
            s: sum(1 for f in fresh if f["status"] == s)
            for s in ("PASS", "WARN", "FAIL")},
        "orders_total": q1(conn, "SELECT count(*) FROM fct_orders"),
        "orders_completed": q1(conn, "SELECT count(*) FROM fct_orders "
                                     "WHERE status='completed'"),
        "units_completed": q1(conn, "SELECT sum(units) FROM fct_orders "
                                    "WHERE status='completed'"),
        "gross_pkr": q1(conn, "SELECT sum(gross_pkr) FROM fct_orders "
                              "WHERE status='completed'"),
        "discount_pkr": q1(conn, "SELECT sum(discount_pkr) FROM fct_orders "
                                 "WHERE status='completed'"),
        "net_revenue_pkr": q1(conn, "SELECT sum(net_pkr) FROM fct_orders "
                                    "WHERE status='completed'"),
        "margin_pkr": q1(conn, "SELECT sum(margin_pkr) FROM fct_orders "
                               "WHERE status='completed'"),
        "paid_pkr_completed": q1(conn, "SELECT sum(paid_pkr) FROM fct_orders "
                                       "WHERE status='completed'"),
        "daily_revenue_pkr": q1(conn, "SELECT sum(net_revenue_pkr) "
                                      "FROM fct_daily_revenue"),
        "daily_rows": q1(conn, "SELECT count(*) FROM fct_daily_revenue"),
        "top_category": conn.execute(
            "SELECT category, sum(gross_sold_pkr) FROM dim_products "
            "GROUP BY category ORDER BY 2 DESC LIMIT 1").fetchone(),
        "customers_total": q1(conn, "SELECT count(*) FROM dim_customers"),
        "customers_with_orders": q1(
            conn, "SELECT count(*) FROM dim_customers "
                  "WHERE completed_orders > 0"),
        "status_mix": dict(conn.execute(
            "SELECT status, count(*) FROM fct_orders GROUP BY status")),
        "channel_mix_completed": dict(conn.execute(
            "SELECT channel, count(*) FROM fct_orders "
            "WHERE status='completed' GROUP BY channel")),
    }
    summary["margin_pct"] = (
        round(100 * summary["margin_pkr"] / summary["net_revenue_pkr"], 1)
        if summary["net_revenue_pkr"] else 0.0)
    top = summary["top_category"]
    summary["top_category"] = (
        {"category": top[0], "gross_pkr": top[1]} if top and top[0]
        else {"category": "-", "gross_pkr": 0})
    (OUT / "dbt_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: summary[k] for k in (
        "models", "dag_edges", "tests_total", "tests_by_status",
        "orders_total", "orders_completed", "net_revenue_pkr",
        "margin_pkr", "margin_pct", "top_category")}, indent=2))
    conn.close()


if __name__ == "__main__":
    main()
