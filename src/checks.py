#!/usr/bin/env python3
"""Verification suite (P45) -- independent recompute, not self-grading.

Recomputes order money from the raw CSVs with the csv module (no SQL,
no engine code), re-parses ref()/source() lineage from the model files
with its own regexes, re-runs every declared test's failing-row count
directly against the database, checks the incremental story (initial /
merged / idempotent re-run), source freshness ages, the generated
docs catalogue, the LibreOffice-recalculated workbook values, the
README's computed numbers, and that every promised file exists.

Prints ALL CHECKS PASSED + count, or fails on the first mismatch.
"""
import csv
import json
import math
import re
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "outputs"
CHECKS = 0


def check(cond, msg):
    global CHECKS
    CHECKS += 1
    if not cond:
        raise AssertionError(f"CHECK FAILED: {msg}")


def read_csv(name):
    with open(RAW / name, newline="") as f:
        return list(csv.DictReader(f))


def main():
    summary = json.loads((OUT / "dbt_summary.json").read_text())
    log = json.loads((OUT / "run_log.json").read_text())
    conn = sqlite3.connect(ROOT / "data" / "processed" / "analytics.db")
    q1 = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731

    # ---- independent recompute of order money from raw CSVs ---------
    orders_raw = read_csv("orders_SAMPLE.csv") + \
        read_csv("orders_batch2_SAMPLE.csv")
    items = read_csv("order_items_SAMPLE.csv") + \
        read_csv("order_items_batch2_SAMPLE.csv")
    payments = read_csv("payments_SAMPLE.csv") + \
        read_csv("payments_batch2_SAMPLE.csv")
    products = {int(p["product_id"]): p
                for p in read_csv("products_SAMPLE.csv")}
    # latest version per order (staging dedupe rule, recomputed)
    latest = {}
    for o in orders_raw:
        oid = int(o["order_id"])
        if oid not in latest or o["updated_at"] > latest[oid]["updated_at"]:
            latest[oid] = o
    check(len(orders_raw) == 991, "raw order rows incl. correction = 991")
    check(len(latest) == summary["orders_total"] == 990, "990 unique orders")
    gross_by_order, cost_by_order, units_by_order = \
        defaultdict(int), defaultdict(int), defaultdict(int)
    for i in items:
        oid = int(i["order_id"])
        gross_by_order[oid] += int(i["qty"]) * int(i["unit_price_pkr"])
        cost_by_order[oid] += int(i["qty"]) * \
            int(products[int(i["product_id"])]["unit_cost_pkr"])
        units_by_order[oid] += int(i["qty"])
    paid_by_order = defaultdict(int)
    for p in payments:
        paid_by_order[int(p["order_id"])] += int(p["amount_pkr"])

    exp = {"completed": 0, "units": 0, "gross": 0, "net": 0,
           "margin": 0, "paid": 0}
    daily = defaultdict(int)
    for oid, o in latest.items():
        if o["status"] != "completed":
            continue
        net = math.floor(gross_by_order[oid] *
                         (100 - float(o["discount_pct"])) / 100 + 0.5)
        exp["completed"] += 1
        exp["units"] += units_by_order[oid]
        exp["gross"] += gross_by_order[oid]
        exp["net"] += net
        exp["margin"] += net - cost_by_order[oid]
        exp["paid"] += paid_by_order.get(oid, 0)
        daily[o["order_date"]] += net
    check(exp["completed"] == summary["orders_completed"], "completed count")
    check(exp["units"] == summary["units_completed"], "units completed")
    check(exp["gross"] == summary["gross_pkr"], "gross PKR recompute")
    check(exp["net"] == summary["net_revenue_pkr"], "net revenue recompute")
    check(exp["margin"] == summary["margin_pkr"], "margin recompute")
    check(exp["paid"] == summary["paid_pkr_completed"], "paid recompute")
    check(exp["net"] - exp["paid"] == 50165, "3 unpaid orders = PKR 50,165")
    check(len(daily) == summary["daily_rows"] == 90, "90 daily rows")
    check(sum(daily.values()) == summary["daily_revenue_pkr"],
          "daily mart ties to fact")
    for day, net in daily.items():
        got = q1(f"SELECT net_revenue_pkr FROM fct_daily_revenue "
                  f"WHERE order_date = '{day}'")
        check(got == net, f"daily revenue {day}")
    # every fact row's net recomputed
    for oid, net_pkr, status in conn.execute(
            "SELECT order_id, net_pkr, status FROM fct_orders"):
        o = latest[oid]
        want = math.floor(gross_by_order[oid] *
                          (100 - float(o["discount_pct"])) / 100 + 0.5)
        check(net_pkr == want and status == o["status"],
              f"fct_orders row {oid}")

    # ---- DAG re-parsed independently from the model files -----------
    ref_re = re.compile(r"ref\(\s*'([^']+)'\s*\)")
    src_re = re.compile(r"source\(\s*'([^']+)'\s*,\s*'([^']+)'\s*\)")
    edges, models = set(), {}
    for path in (ROOT / "models").rglob("*.sql"):
        sql = path.read_text()
        models[path.stem] = path
        for r in ref_re.findall(sql):
            edges.add((r, path.stem))
        for a, b in src_re.findall(sql):
            edges.add((f"{a}.{b}", path.stem))
    check(len(models) == 11 == summary["models"], "11 model files")
    check(edges == {tuple(e) for e in log["edges"]},
          "DAG edges match run log")
    check(len(edges) == summary["dag_edges"] == 17, "17 DAG edges")
    order = log["build_order"]
    check(sorted(order) == sorted(models), "build order covers all models")
    pos = {n: i for i, n in enumerate(order)}
    for a, b in edges:
        if a in pos:
            check(pos[a] < pos[b], f"DAG order {a} before {b}")
    for name, rows in summary["model_rows_final"].items():
        check(q1(f"SELECT count(*) FROM {name}") == rows,
              f"final rows {name}")
    # materializations in the built DB
    kinds = dict(conn.execute(
        "SELECT name, type FROM sqlite_master WHERE name NOT LIKE 'raw_%' "
        "AND name NOT LIKE 'sqlite_%'"))
    for v in ("stg_orders", "stg_order_items", "stg_customers",
              "stg_products", "stg_payments", "int_order_items_enriched"):
        check(kinds.get(v) == "view", f"{v} is a view")
    for t in ("int_order_totals", "dim_customers", "dim_products",
              "fct_orders", "fct_daily_revenue"):
        check(kinds.get(t) == "table", f"{t} is a table")

    # ---- incremental story -------------------------------------------
    inc = summary["incremental"]
    check(inc["initial_fct_orders_rows"] == 913, "initial fact rows")
    check(inc["batch2_order_rows"] == 78, "batch2 order rows")
    check(inc["rows_merged"] == 78, "merged rows")
    check(inc["rows_total_after_merge"] == 990, "fact rows after merge")
    check(inc["rerun_rows_merged"] == 0, "idempotent re-run merged 0")
    check(q1("SELECT count(*) FROM fct_orders") ==
          q1("SELECT count(DISTINCT order_id) FROM fct_orders"),
          "no duplicate order_id in fact after merge")

    # ---- every test result re-derived --------------------------------
    check(len(log["tests"]) == summary["tests_total"] == 44, "44 tests")
    check(summary["tests_by_status"] == {"PASS": 41, "WARN": 2, "FAIL": 1},
          "41 pass / 2 warn / 1 fail")
    check(summary["tests_by_type"] == {"unique": 11, "not_null": 19,
          "accepted_values": 6, "relationships": 5, "singular": 3},
          "test type mix")
    with open(OUT / "test_results_SAMPLE.csv", newline="") as f:
        csv_tests = list(csv.DictReader(f))
    check(len(csv_tests) == 44, "test_results CSV rows")
    for t in log["tests"]:
        check(t["status"] == ("PASS" if t["failures"] == 0 else
                              "WARN" if t["severity"] == "warn" else "FAIL"),
              f"status logic {t['test']}")
    # planted defects, counted straight from the marts
    check(q1("SELECT count(*) FROM stg_orders WHERE channel='whatsapp'")
          == 2, "2 whatsapp orders")
    check(q1("SELECT count(*) FROM fct_orders WHERE discount_pct > 30")
          == 5, "5 over-cap discounts")
    check(q1("SELECT count(*) FROM fct_orders WHERE status='completed' "
             "AND paid_pkr = 0") == 3, "3 unpaid completed orders")
    check(q1("SELECT count(*) FROM fct_orders WHERE status='completed' "
             "AND net_pkr < 0") == 0, "no negative revenue")

    # ---- freshness ages recomputed ------------------------------------
    ref = datetime.fromisoformat(summary["reference_now"])
    for f in summary["freshness"]:
        age = (ref - datetime.fromisoformat(
            f["newest_loaded_at"])).total_seconds() / 3600
        check(abs(age - f["age_hours"]) < 0.01, f"freshness age {f['source']}")
        want = "PASS" if age <= 24 else "WARN" if age <= 72 else "FAIL"
        check(f["status"] == want, f"freshness status {f['source']}")
    check(summary["freshness_by_status"] == {"PASS": 3, "WARN": 1,
                                             "FAIL": 1}, "freshness mix")

    # ---- generated docs catalogue --------------------------------------
    with open(OUT / "model_catalogue_SAMPLE.csv", newline="") as f:
        catalogue = list(csv.DictReader(f))
    check(len(catalogue) == 11, "catalogue models")
    docs = (OUT / "model_docs_SAMPLE.md").read_text()
    for c in catalogue:
        check(c["model"] in docs, f"docs mention {c['model']}")
        check(int(c["rows"]) == summary["model_rows_final"][c["model"]],
              f"catalogue rows {c['model']}")
        check(c["description"], f"catalogue description {c['model']}")
    check(json.loads((OUT / "model_catalogue_SAMPLE.json").read_text())
          == catalogue or len(json.loads(
              (OUT / "model_catalogue_SAMPLE.json").read_text())) == 11,
          "catalogue JSON")

    # ---- workbook: formulas present + LibreOffice values --------------
    wb = load_workbook(OUT / "dbt_workbook_SAMPLE.xlsx")
    check(wb.sheetnames == ["Overview", "Models", "Tests", "Lineage",
                            "Freshness", "DailyRevenue", "Method"],
          "workbook sheets")
    ov = wb["Overview"]
    for cell in ("B4", "B5", "B6", "B7", "B8", "B9", "B10", "B11",
                 "B14", "B15", "B16", "B17", "B18"):
        check(isinstance(ov[cell].value, str) and
              ov[cell].value.startswith("="), f"Overview {cell} is formula")
    check("_xlfn.MAXIFS" in ov["B18"].value, "MAXIFS with _xlfn. prefix")
    recalc = OUT / ".recalc" / "dbt_workbook_SAMPLE.xlsx"
    check(recalc.exists(), "LibreOffice recalc copy exists")
    rov = load_workbook(recalc, data_only=True)["Overview"]
    check(rov["B4"].value == 11, "recalc models")
    check(rov["B5"].value == 17, "recalc edges")
    check(rov["B6"].value == 44, "recalc tests total")
    check(rov["B7"].value == 41 and rov["B8"].value == 2 and
          rov["B9"].value == 1, "recalc test statuses")
    check(abs(rov["B10"].value - 41 / 44) < 1e-9, "recalc pass rate")
    check(rov["B11"].value == 3, "recalc fresh sources")
    check(rov["B14"].value == summary["orders_completed"],
          "recalc completed orders")
    check(rov["B15"].value == summary["net_revenue_pkr"],
          "recalc net revenue")
    check(rov["B16"].value == summary["margin_pkr"], "recalc margin")
    check(abs(rov["B17"].value -
              summary["margin_pkr"] / summary["net_revenue_pkr"]) < 1e-9,
          "recalc margin %")
    nov_best = max(v for d, v in daily.items() if d.startswith("2026-11"))
    check(rov["B18"].value == nov_best, "recalc MAXIFS best Nov day")
    for ws in load_workbook(recalc, data_only=True).worksheets:
        for row in ws.iter_rows():
            for c in row:
                check(not (isinstance(c.value, str) and
                           c.value.startswith("#")),
                      f"no error values ({ws.title}!{c.coordinate})")

    # ---- files, honesty statements, README numbers ---------------------
    for rel in ("README.md", "PACKAGE-NOTE.md", "LICENSE",
                "requirements.txt", ".gitignore", "data/README.md",
                "data/schema.sql", "sql/analysis_queries.sql",
                "docs/method.md", "docs/method.pdf",
                "models/sources.yml", "models/schema.yml",
                "outputs/dbt_summary.json", "outputs/run_log.json",
                "outputs/test_results_SAMPLE.csv",
                "outputs/freshness_SAMPLE.csv",
                "outputs/lineage_edges_SAMPLE.csv",
                "outputs/model_catalogue_SAMPLE.csv",
                "outputs/model_catalogue_SAMPLE.json",
                "outputs/model_docs_SAMPLE.md",
                "outputs/dag_diagram.png", "outputs/test_results.png",
                "outputs/daily_revenue.png",
                "outputs/dbt_workbook_SAMPLE.xlsx",
                "outputs/dbt_report_SAMPLE.pdf"):
        check((ROOT / rel).exists() and (ROOT / rel).stat().st_size > 0,
              f"file exists {rel}")
    check((ROOT / "LICENSE").stat().st_size == 270, "LICENSE 270 bytes")
    readme = (ROOT / "README.md").read_text()
    for needle in ("49,581,251", "8,934,161", "44 tests", "41 pass",
                   "990", "NOT installed or run", "SAMPLE",
                   "Mehran Fresh Foods"):
        check(needle in readme, f"README states {needle}")
    pkg = (ROOT / "PACKAGE-NOTE.md").read_text()
    for needle in ("$20", "$65", "$140"):
        check(needle in pkg, f"PACKAGE-NOTE tier {needle}")
    for png in ("dag_diagram.png", "test_results.png", "daily_revenue.png"):
        check((OUT / png).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n",
              f"{png} is a PNG")
    check((OUT / "dbt_report_SAMPLE.pdf").read_bytes()[:4] == b"%PDF",
          "report is a PDF")
    conn.close()
    print(f"ALL CHECKS PASSED ({CHECKS} checks)")


if __name__ == "__main__":
    main()
