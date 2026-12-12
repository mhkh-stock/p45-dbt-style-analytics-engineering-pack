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
With --client the SAMPLE-number assertions are skipped and only the
generic invariants run, so client-shaped data is graded on tie-outs
and re-derived tests, not on the SAMPLE's planted numbers.
"""
import csv
import json
import math
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import yaml
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))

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


SAMPLE = "--client" not in sys.argv


def main():
    for rel in ("outputs/dbt_summary.json", "outputs/run_log.json",
                "data/processed/analytics.db"):
        if not (ROOT / rel).exists():
            print(f"FAIL: {rel} missing; run src/run_all.py first",
                  file=sys.stderr)
            raise SystemExit(1)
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
    if SAMPLE:
        check(len(orders_raw) == 991,
              "raw order rows incl. correction = 991")
    check(len(latest) == summary["orders_total"], "unique orders = fact")
    if SAMPLE:
        check(summary["orders_total"] == 990, "990 unique orders")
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
    if SAMPLE:
        check(exp["net"] - exp["paid"] == 50165,
              "3 unpaid orders = PKR 50,165")
    check(len(daily) == summary["daily_rows"], "daily rows = daily mart")
    if SAMPLE:
        check(summary["daily_rows"] == 90, "90 daily rows")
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
    check(len(models) == summary["models"], "model files = summary")
    if SAMPLE:
        check(summary["models"] == 11, "11 model files")
    check(edges == {tuple(e) for e in log["edges"]},
          "DAG edges match run log")
    check(len(edges) == summary["dag_edges"], "DAG edges = summary")
    if SAMPLE:
        check(summary["dag_edges"] == 17, "17 DAG edges")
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
    check(inc["rows_total_after_merge"] == summary["orders_total"],
          "fact rows after merge = orders total")
    check(inc["rerun_rows_merged"] == 0, "idempotent re-run merged 0")
    if SAMPLE:
        check(inc["initial_fct_orders_rows"] == 913, "initial fact rows")
        check(inc["batch2_order_rows"] == 78, "batch2 order rows")
        check(inc["batch2_new_orders"] == 77, "batch2 new orders")
        check(inc["batch2_corrections"] == 1, "batch2 corrections")
        check(inc["rows_merged"] == 78, "merged rows")
        check(inc["rows_total_after_merge"] == 990,
              "fact rows after merge")
    check(q1("SELECT count(*) FROM fct_orders") ==
          q1("SELECT count(DISTINCT order_id) FROM fct_orders"),
          "no duplicate order_id in fact after merge")

    # ---- every test result re-derived -------------------------------
    # Each declared test's failing-row count is recomputed here with
    # independent SQL (not the engine's), so a broken test compiler
    # that always reports 0 failures cannot pass this suite.
    check(len(log["tests"]) == summary["tests_total"], "tests total")
    if SAMPLE:
        check(summary["tests_total"] == 52, "52 tests")
        check(summary["tests_by_status"] == {"PASS": 49, "WARN": 2,
              "FAIL": 1}, "49 pass / 2 warn / 1 fail")
        check(summary["tests_by_type"] == {"unique": 11, "not_null": 26,
              "accepted_values": 6, "relationships": 5, "singular": 4},
              "test type mix")
    with open(OUT / "test_results_SAMPLE.csv", newline="") as f:
        csv_tests = list(csv.DictReader(f))
    check(len(csv_tests) == summary["tests_total"], "test_results CSV rows")
    for t in log["tests"]:
        check(t["status"] == ("PASS" if t["failures"] == 0 else
                              "WARN" if t["severity"] == "warn" else "FAIL"),
              f"status logic {t['test']}")
    schema = yaml.safe_load(
        (ROOT / "models" / "schema.yml").read_text())["models"]
    expected = {}
    for model in schema:
        for col in model.get("columns", []):
            for test in col.get("tests", []):
                kind, opts = (test, {}) if isinstance(test, str) \
                    else next(iter(test.items()))
                m, c = model["name"], col["name"]
                if kind == "unique":
                    n = q1(f"SELECT count(*) FROM (SELECT {c} FROM {m} "
                           f"GROUP BY {c} HAVING count(*) > 1)")
                elif kind == "not_null":
                    n = q1(f"SELECT count(*) FROM {m} WHERE {c} IS NULL")
                elif kind == "accepted_values":
                    vals = opts["values"]
                    ph = ",".join("?" * len(vals))
                    n = conn.execute(
                        f"SELECT count(*) FROM {m} WHERE {c} "
                        f"NOT IN ({ph})", vals).fetchone()[0]
                elif kind == "relationships":
                    n = q1(
                        f"SELECT count(*) FROM {m} child LEFT JOIN "
                        f"{opts['to']} parent "
                        f"ON parent.{opts['field']} = child.{c} "
                        f"WHERE child.{c} IS NOT NULL "
                        f"AND parent.{opts['field']} IS NULL")
                else:
                    raise AssertionError(f"unknown test kind {kind}")
                expected[f"{kind}_{m}_{c}"] = n
    for path in sorted((ROOT / "tests").glob("*.sql")):
        sql = path.read_text()
        compiled = re.sub(
            r"\{\{\s*source\(\s*['\"]([^'\"]+)['\"]\s*,"
            r"\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}",
            lambda mm: f"raw_{mm.group(2)}", sql)
        compiled = re.sub(
            r"\{\{\s*ref\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}",
            lambda mm: mm.group(1), compiled).strip().rstrip(";")
        expected[path.stem] = q1(
            f"SELECT count(*) FROM ({compiled})")
    check(set(expected) == {t["test"] for t in log["tests"]},
          "every declared test appears in the run log")
    for t in log["tests"]:
        check(t["failures"] == expected[t["test"]],
              f"re-derived failures {t['test']}")
    # planted defects, counted straight from the marts
    if SAMPLE:
        check(q1("SELECT count(*) FROM stg_orders "
                 "WHERE channel='whatsapp'") == 2, "2 whatsapp orders")
        check(q1("SELECT count(*) FROM fct_orders "
                 "WHERE discount_pct > 30") == 5, "5 over-cap discounts")
        check(q1("SELECT count(*) FROM fct_orders "
                 "WHERE status='completed' AND paid_pkr <> net_pkr") == 3,
              "3 completed orders not paid in full")
        check(q1("SELECT count(*) FROM fct_orders "
                 "WHERE status='completed' AND net_pkr < 0") == 0,
              "no negative revenue")

    # ---- freshness ages recomputed ------------------------------------
    ref = datetime.fromisoformat(summary["reference_now"])
    for f in summary["freshness"]:
        if f["newest_loaded_at"] is None:
            check(f["status"] == "FAIL" and f["age_hours"] is None,
                  f"empty source is freshness FAIL {f['source']}")
            continue
        age = (ref - datetime.fromisoformat(
            f["newest_loaded_at"])).total_seconds() / 3600
        check(abs(age - f["age_hours"]) < 0.01, f"freshness age {f['source']}")
        want = ("FAIL" if age < 0 else
                "PASS" if age <= f["warn_after_hours"] else
                "WARN" if age <= f["error_after_hours"] else "FAIL")
        check(f["status"] == want, f"freshness status {f['source']}")
    if SAMPLE:
        check(summary["freshness_by_status"] == {"PASS": 3, "WARN": 1,
                                                 "FAIL": 1},
              "freshness mix")

    # ---- generated docs catalogue --------------------------------------
    with open(OUT / "model_catalogue_SAMPLE.csv", newline="") as f:
        catalogue = list(csv.DictReader(f))
    check(len(catalogue) == summary["models"], "catalogue models")
    docs = (OUT / "model_docs_SAMPLE.md").read_text()
    for c in catalogue:
        check(c["model"] in docs, f"docs mention {c['model']}")
        check(int(c["rows"]) == summary["model_rows_final"][c["model"]],
              f"catalogue rows {c['model']}")
        check(c["description"], f"catalogue description {c['model']}")
    catalogue_json = json.loads(
        (OUT / "model_catalogue_SAMPLE.json").read_text())
    check(len(catalogue_json) == len(catalogue), "catalogue JSON rows")
    for csv_row, json_row in zip(catalogue, catalogue_json):
        for key, value in csv_row.items():
            check(str(json_row[key]) == value,
                  f"catalogue JSON {csv_row['model']}.{key}")
    # lineage + freshness CSVs match the run log exactly
    with open(OUT / "lineage_edges_SAMPLE.csv", newline="") as f:
        check([list(r.values()) for r in csv.DictReader(f)]
              == [list(e) for e in log["edges"]], "lineage CSV = log")
    with open(OUT / "freshness_SAMPLE.csv", newline="") as f:
        fresh_csv = list(csv.DictReader(f))
    check([r["source"] for r in fresh_csv]
          == [f["source"] for f in log["freshness"]],
          "freshness CSV sources")
    check([r["status"] for r in fresh_csv]
          == [f["status"] for f in log["freshness"]],
          "freshness CSV statuses")
    # every analysis query executes against the built database
    queries = [q for q in (ROOT / "sql" / "analysis_queries.sql")
               .read_text().split(";") if "SELECT" in q.upper()]
    check(len(queries) == 10, "10 analysis queries")
    for i, query in enumerate(queries, 1):
        check(conn.execute(query).fetchall() is not None,
              f"analysis query {i} executes")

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
    check(rov["B4"].value == summary["models"], "recalc models")
    check(rov["B5"].value == summary["dag_edges"], "recalc edges")
    check(rov["B6"].value == summary["tests_total"], "recalc tests total")
    check(rov["B7"].value == summary["tests_by_status"]["PASS"]
          and rov["B8"].value == summary["tests_by_status"]["WARN"]
          and rov["B9"].value == summary["tests_by_status"]["FAIL"],
          "recalc test statuses")
    check(abs(rov["B10"].value - summary["tests_by_status"]["PASS"]
              / summary["tests_total"]) < 1e-9, "recalc pass rate")
    check(rov["B11"].value == summary["freshness_by_status"]["PASS"],
          "recalc fresh sources")
    check(rov["B13"].value == summary["orders_total"],
          "recalc fct_orders rows formula")
    check(rov["B14"].value == summary["orders_completed"],
          "recalc completed orders")
    check(rov["B15"].value == summary["net_revenue_pkr"],
          "recalc net revenue")
    check(rov["B16"].value == summary["margin_pkr"], "recalc margin")
    check(abs(rov["B17"].value -
              summary["margin_pkr"] / summary["net_revenue_pkr"]) < 1e-9,
          "recalc margin %")
    latest_month = max(d[:7] for d in daily)
    month_best = max(v for d, v in daily.items()
                     if d.startswith(latest_month))
    check(rov["B18"].value == month_best,
          "recalc MAXIFS best day, latest month")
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
    needles = ("NOT installed or run", "SAMPLE", "Mehran Fresh Foods")
    if SAMPLE:
        needles += ("49,581,251", "8,934,161", "52 tests", "49 pass",
                    "990")
    for needle in needles:
        check(needle in readme, f"README states {needle}")
    pkg = (ROOT / "PACKAGE-NOTE.md").read_text()
    for needle in ("$20", "$65", "$140"):
        check(needle in pkg, f"PACKAGE-NOTE tier {needle}")
    # report PDF text carries the headline + honesty statement
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        text = subprocess.run(
            [pdftotext, str(OUT / "dbt_report_SAMPLE.pdf"), "-"],
            capture_output=True, text=True).stdout
        check(f"{summary['net_revenue_pkr']:,}" in text,
              "report PDF states net revenue")
        check("not installed or run" in text.lower(),
              "report PDF states real dbt not run")
    for png in ("dag_diagram.png", "test_results.png", "daily_revenue.png"):
        check((OUT / png).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n",
              f"{png} is a PNG")
    check((OUT / "dbt_report_SAMPLE.pdf").read_bytes()[:4] == b"%PDF",
          "report is a PDF")
    # ---- regression: engine edge cases (variant-proven defects) -----
    import engine
    # ref()/source() parsing: double quotes work, comments do not
    # invent edges, a repeated ref is one edge
    code = engine._code_only(
        "-- see ref('old_model')\n"
        "select * from {{ ref(\"stg_orders\") }} a "
        "join {{ ref('stg_orders') }} b on 1 = 1")
    check(engine._dedupe(engine.REF_RE.findall(code)) == ["stg_orders"],
          "ref parsing: quotes/comment/duplicate")
    check(engine.parse_config(
        '-- config(materialized="incremental", unique_key="order_id")')
        ["materialized"] == "incremental", "config double quotes")
    # incremental merge: empty target, equal/older updated_at
    # correction, upstream delete, idempotent re-run
    unit = sqlite3.connect(":memory:")
    unit.execute("CREATE TABLE src (order_id INTEGER, "
                 "updated_at TEXT, status TEXT)")
    unit.execute("CREATE TABLE fct (order_id INTEGER, "
                 "updated_at TEXT, status TEXT)")
    unit.executemany("INSERT INTO src VALUES (?, ?, ?)", [
        (1, "2026-01-02 10:00:00", "pending"),
        (2, "2026-01-02 10:00:00", "pending")])
    model = {"name": "fct", "sql": "select * from src",
             "config": {"materialized": "incremental",
                        "unique_key": "order_id"}}
    merged, total, _, _ = engine.run_incremental(unit, model)
    check((merged, total) == (2, 2), "incremental into empty target")
    unit.execute("UPDATE src SET status='completed' WHERE order_id=1")
    unit.execute("UPDATE src SET status='completed', "
                 "updated_at='2025-12-31 09:00:00' WHERE order_id=2")
    merged, total, _, _ = engine.run_incremental(unit, model)
    check(merged == 2, "equal/older updated_at corrections merge")
    check(unit.execute("SELECT count(*) FROM fct "
                       "WHERE status='completed'").fetchone()[0] == 2,
          "corrections replaced their rows")
    merged, _, _, _ = engine.run_incremental(unit, model)
    check(merged == 0, "incremental re-run merges 0")
    unit.execute("DELETE FROM src WHERE order_id=2")
    merged, total, _, deleted = engine.run_incremental(unit, model)
    check((total, deleted) == (1, 1), "upstream delete removes fact row")
    unit.close()
    # freshness: empty source and future load are FAIL, not a crash
    unit = sqlite3.connect(":memory:")
    for table in ("orders", "order_items", "payments", "customers",
                  "products"):
        unit.execute(f"CREATE TABLE raw_{table} (_loaded_at TEXT)")
    unit.execute("INSERT INTO raw_orders VALUES ('2999-01-01 00:00:00')")
    fresh = {f["source"]: f["status"] for f in engine.freshness(unit)}
    check(fresh["raw.orders"] == "FAIL", "future load freshness FAIL")
    check(fresh["raw.products"] == "FAIL", "empty source freshness FAIL")
    unit.close()
    conn.close()
    print(f"ALL CHECKS PASSED ({CHECKS} checks)")


if __name__ == "__main__":
    main()
