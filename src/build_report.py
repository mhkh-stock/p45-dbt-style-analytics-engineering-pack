#!/usr/bin/env python3
"""3-page PDF report (P45): DAG, tests, incremental, freshness, marts."""
import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
NAVY = colors.HexColor("#1f3a5f")
ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], textColor=NAVY, fontSize=17)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], textColor=NAVY)
BODY = ParagraphStyle("B", parent=ss["BodyText"], fontSize=10.5, leading=15)


def tbl(data, widths):
    t = Table(data, colWidths=widths)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#eef4fa")]),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def main():
    s = json.loads((OUT / "dbt_summary.json").read_text())
    log = json.loads((OUT / "run_log.json").read_text())
    inc = s["incremental"]
    e = []
    e.append(Paragraph("P45 — dbt-Style Analytics Engineering Pack", H1))
    e.append(Paragraph(
        "Mehran Fresh Foods, Hyderabad (<b>fictional, SAMPLE data</b>) · "
        f"{s['period']} · sources → staging → intermediate "
        "→ marts, with a model DAG, schema tests, an incremental fact, "
        "source freshness and generated docs.", BODY))
    e.append(Spacer(1, 3 * mm))
    e.append(Paragraph(
        "<b>Honest scope:</b> real dbt was <b>not</b> installed or run. "
        "dbt's concepts are reimplemented on SQLite in <font face='Courier'>"
        "src/engine.py</font> so every number here is computed and "
        "re-verifiable; the same models, tests and docs move to real dbt "
        "on a client warehouse with only the connection changed.", BODY))
    e.append(Spacer(1, 3 * mm))
    e.append(tbl([
        ["Headline", "Value"],
        ["Models (" + " / ".join(
            f"{count} {layer}"
            for layer, count in s["models_by_layer"].items()) + ")",
         str(s["models"])],
        ["DAG edges parsed from ref()/source()", str(s["dag_edges"])],
        ["Tests", f"{s['tests_total']} — {s['tests_by_status']['PASS']} "
                  f"pass, {s['tests_by_status']['WARN']} warn, "
                  f"{s['tests_by_status']['FAIL']} fail"],
        ["Orders in fct_orders", f"{s['orders_total']:,} "
                                 f"({s['orders_completed']:,} completed)"],
        ["Net revenue, completed (PKR)", f"{s['net_revenue_pkr']:,}"],
        ["Margin (PKR / % of net)",
         f"{s['margin_pkr']:,} / {s['margin_pct']}%"],
        ["Incremental merge (batch 2)",
         f"{inc['rows_merged']} rows merged, re-run merged "
         f"{inc['rerun_rows_merged']} (idempotent)"],
    ], [95 * mm, 75 * mm]))
    e.append(PageBreak())

    e.append(Paragraph("The model DAG", H2))
    e.append(Paragraph(
        "Every model is one SQL file. Lineage is not drawn by hand: the "
        "engine parses <font face='Courier'>ref()</font> and "
        "<font face='Courier'>source()</font> out of each file, builds "
        "the DAG, topologically sorts it, and builds in that order — "
        "so the diagram below cannot drift from the code.", BODY))
    e.append(Image(str(OUT / "dag_diagram.png"), width=175 * mm,
                   height=94 * mm))
    e.append(Paragraph("Tests: what passed, what did not", H2))
    e.append(Paragraph(
        f"{s['tests_total']} tests run after the build: unique, not_null, "
        "relationships and accepted_values declared in "
        "<font face='Courier'>models/schema.yml</font>, plus singular "
        "SQL tests in <font face='Courier'>tests/</font>. The failures "
        "are planted SAMPLE defects, named rather than hidden:", BODY))
    rows = [["Test", "Status", "Failing rows"]]
    for t in s["test_failures"]:
        rows.append([t["test"], t["status"], str(t["failures"])])
    e.append(tbl(rows, [95 * mm, 30 * mm, 45 * mm]))
    e.append(Spacer(1, 2 * mm))
    e.append(Image(str(OUT / "test_results.png"), width=150 * mm,
                   height=77 * mm))
    e.append(PageBreak())

    e.append(Paragraph("Incremental fact + source freshness", H2))
    e.append(Paragraph(
        f"<font face='Courier'>fct_orders</font> first built "
        f"{inc['initial_fct_orders_rows']:,} orders. Batch 2 then landed "
        f"{inc['batch2_order_rows']} order rows "
        f"({inc.get('batch2_new_orders')} new orders + "
        f"{inc.get('batch2_corrections')} late correction(s)). The "
        "merge took new/changed rows only (every column compared "
        f"with the row already loaded; watermark "
        f"{inc['watermark_updated_at']}), "
        f"merged {inc['rows_merged']} rows by delete+insert on "
        f"order_id — each correction replaced its old row instead of "
        f"duplicating it — giving {inc['rows_total_after_merge']:,} "
        f"orders. Re-running the same merge merged "
        f"{inc['rerun_rows_merged']} rows: idempotent.", BODY))
    e.append(Spacer(1, 2 * mm))
    rows = [["Source", "Newest load", "Age (h)", "Status"]]
    for f in s["freshness"]:
        rows.append([f["source"], f["newest_loaded_at"],
                     str(f["age_hours"]), f["status"]])
    e.append(tbl(rows, [45 * mm, 50 * mm, 30 * mm, 45 * mm]))
    stale = ", ".join(
        f"{f['source']} ({f['age_hours']}h, {f['status']})"
        for f in s["freshness"] if f["status"] != "PASS") or "none"
    e.append(Paragraph(
        f"Freshness judged at {s['reference_now']} against the "
        "warn/error thresholds in models/sources.yml. Stale in the "
        f"SAMPLE on purpose: {stale} — the check finds them before a "
        "report quietly uses old master data.", BODY))
    e.append(Paragraph("The marts answer the business question", H2))
    e.append(Image(str(OUT / "daily_revenue.png"), width=165 * mm,
                   height=69 * mm))
    e.append(Paragraph(
        f"Completed orders: {s['orders_completed']:,}; units "
        f"{s['units_completed']:,}; gross PKR {s['gross_pkr']:,}; "
        f"discounts PKR {s['discount_pkr']:,}; net revenue PKR "
        f"{s['net_revenue_pkr']:,}, identical in fct_orders and "
        f"fct_daily_revenue ({s['daily_rows']} days). Top category by "
        f"gross sold: {s['top_category']['category']} "
        f"(PKR {s['top_category']['gross_pkr']:,}). "
        f"{s['customers_with_orders']} of {s['customers_total']} "
        "customers have completed orders. "
        "Docs for every model are generated from the YAML into "
        "<font face='Courier'>outputs/model_docs_SAMPLE.md</font> and "
        "the catalogue CSV/JSON — edit the YAML, regenerate, done.",
        BODY))
    doc = SimpleDocTemplate(
        str(OUT / "dbt_report_SAMPLE.pdf"), pagesize=A4,
        leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
        title="P45 dbt-style analytics engineering report (SAMPLE)")
    doc.build(e)
    print("wrote outputs/dbt_report_SAMPLE.pdf")


if __name__ == "__main__":
    main()
