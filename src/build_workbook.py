#!/usr/bin/env python3
"""Excel workbook with LIVE formulas (P45).

Overview KPIs are formulas over the Models / Tests / Freshness /
DailyRevenue sheets, so fixing a failing test or adding a model moves
the numbers. Recalculated in LibreOffice by src/recalc.py and verified
by src/checks.py.
"""
import csv
import json
import sqlite3
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
NAVY = PatternFill("solid", fgColor="1F3A5F")
TEAL = PatternFill("solid", fgColor="1B8A7A")
WHITE_BOLD = Font(color="FFFFFF", bold=True)
TITLE = Font(size=15, bold=True, color="1F3A5F")
BOLD = Font(bold=True)
PKR = '#,##0'


def sheet_table(ws, headers, rows, widths, money_cols=()):
    for j, h in enumerate(headers, 1):
        c = ws.cell(row=1, column=j, value=h)
        c.fill, c.font = NAVY, WHITE_BOLD
        ws.column_dimensions[get_column_letter(j)].width = widths[j - 1]
    for i, row in enumerate(rows, 2):
        for j, v in enumerate(row, 1):
            c = ws.cell(row=i, column=j, value=v)
            if j in money_cols and isinstance(v, (int, float)):
                c.number_format = PKR
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"


def main():
    summary = json.loads((OUT / "dbt_summary.json").read_text())
    log = json.loads((OUT / "run_log.json").read_text())
    conn = sqlite3.connect(ROOT / "data" / "processed" / "analytics.db")
    daily = conn.execute(
        "SELECT order_date, substr(order_date,1,7), completed_orders, "
        "units, gross_pkr, discount_pkr, net_revenue_pkr, margin_pkr "
        "FROM fct_daily_revenue ORDER BY order_date").fetchall()
    conn.close()
    with open(OUT / "model_catalogue_SAMPLE.csv", newline="") as f:
        catalogue = list(csv.DictReader(f))

    wb = Workbook()

    # --- data sheets first (Overview formulas point at them) ----------
    ws = wb.active
    ws.title = "Models"
    sheet_table(
        ws, ["Model", "Layer", "Materialization", "Rows", "Columns",
             "Tests", "Depends on", "Description"],
        [[c["model"], c["layer"], c["materialization"], int(c["rows"]),
          int(c["column_count"]), int(c["tests"]), c["depends_on"],
          c["description"]] for c in catalogue],
        [28, 15, 16, 10, 10, 8, 42, 60])

    ws = wb.create_sheet("Tests")
    sheet_table(
        ws, ["Test", "Type", "Model", "Column", "Severity", "Failures",
             "Status"],
        [[t["test"], t["type"], t["model"], t["column"], t["severity"],
          t["failures"], t["status"]] for t in log["tests"]],
        [52, 17, 28, 15, 11, 11, 10])

    ws = wb.create_sheet("Lineage")
    sheet_table(ws, ["From node", "To model"],
                [list(e) for e in log["edges"]], [34, 34])

    ws = wb.create_sheet("Freshness")
    sheet_table(
        ws, ["Source", "Newest loaded at", "Age (hours)", "Warn after (h)",
             "Error after (h)", "Status"],
        [[f["source"], f["newest_loaded_at"], f["age_hours"],
          f["warn_after_hours"], f["error_after_hours"], f["status"]]
         for f in log["freshness"]],
        [22, 22, 13, 15, 16, 10])

    ws = wb.create_sheet("DailyRevenue")
    sheet_table(
        ws, ["Date", "Month", "Completed orders", "Units", "Gross PKR",
             "Discount PKR", "Net revenue PKR", "Margin PKR"],
        [list(r) for r in daily],
        [13, 10, 17, 10, 15, 15, 17, 15], money_cols=(5, 6, 7, 8))

    # --- Overview with live formulas ----------------------------------
    ws = wb.create_sheet("Overview", 0)
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 24
    ws.column_dimensions["C"].width = 58
    ws["A1"] = "P45 — dbt-Style Analytics Engineering Pack (SAMPLE)"
    ws["A1"].font = TITLE
    ws["A2"] = (f"Mehran Fresh Foods, Hyderabad (fictional) · "
                f"{summary['period']} · dbt concepts on SQLite — real "
                "dbt NOT run. Blue cells are live formulas.")
    ws["A2"].alignment = Alignment(wrap_text=True)
    n_tests, n_models, n_daily = len(log["tests"]), len(catalogue), len(daily)
    n_fresh = len(log["freshness"])
    inc = summary["incremental"]
    layers_note = " + ".join(
        f"{layer} {count}"
        for layer, count in summary["models_by_layer"].items())
    stale_note = ", ".join(
        f"{f['source']} {f['age_hours']}h {f['status']}"
        for f in log["freshness"] if f["status"] != "PASS") or "none stale"
    best_month = max((r[1] for r in daily), default="-")
    rows = [
        ("Models in DAG", f"=COUNTA(Models!A2:A{n_models + 1})",
         layers_note),
        ("Lineage edges (ref/source)",
         f"=COUNTA(Lineage!A2:A{len(log['edges']) + 1})",
         "parsed from the model SQL files"),
        ("Tests total", f"=COUNTA(Tests!A2:A{n_tests + 1})",
         "schema tests from YAML + singular SQL tests"),
        ("Tests PASS", f'=COUNTIF(Tests!G2:G{n_tests + 1},"PASS")', ""),
        ("Tests WARN", f'=COUNTIF(Tests!G2:G{n_tests + 1},"WARN")',
         "warn severity: reported, build not failed"),
        ("Tests FAIL", f'=COUNTIF(Tests!G2:G{n_tests + 1},"FAIL")',
         "failing tests are named on the Tests sheet, not hidden"),
        ("Test pass rate", None, "PASS / total"),
        ("Sources fresh (PASS)",
         f'=COUNTIF(Freshness!F2:F{n_fresh + 1},"PASS")',
         f"of {n_fresh} sources"),
        ("Sources stale WARN / FAIL",
         f'=COUNTIF(Freshness!F2:F{n_fresh + 1},"WARN")&" / "'
         f'&COUNTIF(Freshness!F2:F{n_fresh + 1},"FAIL")',
         stale_note),
        ("fct_orders rows (final)",
         f'=SUMIF(Models!A2:A{n_models + 1},"fct_orders",'
         f'Models!D2:D{n_models + 1})',
         f"initial {inc['initial_fct_orders_rows']}, batch 2 merged "
         f"{inc['rows_merged']} new/changed rows "
         f"({inc.get('batch2_new_orders')} new orders + "
         f"{inc.get('batch2_corrections')} correction(s) replacing "
         f"their row); re-run merged {inc['rerun_rows_merged']}"),
        ("Completed orders",
         f"=SUM(DailyRevenue!C2:C{n_daily + 1})", "from fct_daily_revenue"),
        ("Net revenue PKR (completed)",
         f"=SUM(DailyRevenue!G2:G{n_daily + 1})",
         "ties to fct_orders net for completed orders"),
        ("Margin PKR", f"=SUM(DailyRevenue!H2:H{n_daily + 1})", ""),
        ("Margin % of net revenue", None, ""),
        (f"Best day net revenue PKR ({best_month})",
         f'=_xlfn.MAXIFS(DailyRevenue!G2:G{n_daily + 1},'
         f'DailyRevenue!B2:B{n_daily + 1},"{best_month}")',
         "MAXIFS over the daily mart, latest month in the data"),
        ("Top category (gross sold)",
         summary["top_category"]["category"],
         f"PKR {summary['top_category']['gross_pkr']:,} gross on "
         "completed orders"),
    ]
    r = 4
    for label, value, note in rows:
        ws.cell(row=r, column=1, value=label).font = BOLD
        c = ws.cell(row=r, column=2, value=value)
        if isinstance(value, str) and value.startswith("="):
            c.fill = PatternFill("solid", fgColor="DCE9F5")
        ws.cell(row=r, column=3, value=note)
        r += 1
    # pass rate + margin % reference the formula cells above them
    ws["B10"] = "=IF(B6=0,0,B7/B6)"       # Tests PASS / Tests total
    ws["B10"].number_format = "0.0%"
    ws["B10"].fill = PatternFill("solid", fgColor="DCE9F5")
    ws["B17"] = "=IF(B15=0,0,B16/B15)"    # Margin / Net revenue
    ws["B17"].number_format = "0.0%"
    ws["B17"].fill = PatternFill("solid", fgColor="DCE9F5")
    for cell in ("B15", "B16", "B18"):
        ws[cell].number_format = PKR

    ws = wb.create_sheet("Method")
    ws.column_dimensions["A"].width = 110
    lines = [
        "How this project works (dbt-style, honestly on SQLite)",
        "",
        "Real dbt was NOT installed or run for this SAMPLE. The concepts",
        "are reimplemented in src/engine.py so every claim is verifiable:",
        "sources -> staging (stg_*) -> intermediate (int_*) -> marts",
        "(dim_/fct_), ref()/source() parsed from each model .sql file,",
        "the DAG topologically sorted, materializations view/table/",
        "incremental, schema tests declared in models/schema.yml,",
        "singular tests in tests/*.sql, source freshness from",
        "models/sources.yml, docs generated from the YAML.",
        "",
        "Incremental: fct_orders merges new/changed rows only",
        "(delete+insert on order_id, every column compared, so a late",
        "correction is caught even at/before the watermark). Batch 2",
        f"merged {inc['rows_merged']} rows "
        f"({inc.get('batch2_new_orders')} new orders + "
        f"{inc.get('batch2_corrections')} correction(s) replacing "
        "their row);",
        f"re-running merged {inc['rerun_rows_merged']} — idempotent.",
        "",
        "On a client warehouse the same models/tests/docs move to real",
        "dbt; only the connection profile and Jinja config blocks change.",
        "Full run-book: docs/method.md.",
    ]
    for i, line in enumerate(lines, 1):
        c = ws.cell(row=i, column=1, value=line)
        if i == 1:
            c.font = TITLE

    path = OUT / "dbt_workbook_SAMPLE.xlsx"
    wb.save(path)
    print(f"wrote {path} (7 sheets, live formulas on Overview)")


if __name__ == "__main__":
    main()
