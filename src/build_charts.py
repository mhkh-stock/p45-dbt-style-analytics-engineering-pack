#!/usr/bin/env python3
"""Charts: model DAG diagram, test results, daily revenue (P45)."""
import csv
import json
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
NAVY, TEAL, AMBER, RED, GREY = "#1f3a5f", "#1b8a7a", "#d99a16", "#c0392b", "#6b7280"


def dag_diagram(summary, log):
    # nodes/layers come from the generated catalogue + lineage edges,
    # never a typed list: a new model or source must appear in the
    # diagram (and its edges must draw) without editing this file
    with open(OUT / "model_catalogue_SAMPLE.csv", newline="") as f:
        catalogue = list(csv.DictReader(f))
    layer_order = ["staging", "intermediate", "marts"]
    layers = [("sources",
               sorted({a for a, _ in log["edges"]
                       if a.startswith("raw.")}), GREY)]
    colours = {"staging": TEAL, "intermediate": NAVY, "marts": AMBER}
    seen_layers = layer_order + sorted(
        {c["layer"] for c in catalogue} - set(layer_order))
    for layer in seen_layers:
        nodes = [c["model"] for c in catalogue if c["layer"] == layer]
        if nodes:
            layers.append((layer, nodes, colours.get(layer, GREY)))
    incremental = {c["model"] for c in catalogue
                   if c["materialization"] == "incremental"}
    pos = {}
    fig, ax = plt.subplots(figsize=(13, 7))
    for li, (layer, nodes, colour) in enumerate(layers):
        x = li * 3.2
        ax.text(x + 1.1, 10.6, layer.upper(), ha="center", fontsize=11,
                fontweight="bold", color=colour)
        for i, node in enumerate(nodes):
            y = 9.4 - i * (8.6 / max(len(nodes) - 1, 1)) if len(nodes) > 1 \
                else 5.0
            pos[node] = (x, y)
            ax.add_patch(FancyBboxPatch(
                (x, y - 0.42), 2.2, 0.84,
                boxstyle="round,pad=0.04,rounding_size=0.12",
                facecolor=colour, edgecolor="white", alpha=0.92))
            label = node + ("\n(incremental)" if node in incremental
                            else "")
            ax.text(x + 1.1, y, label, ha="center", va="center",
                    fontsize=8.5, color="white", fontweight="bold")
    for a, b in log["edges"]:
        if a not in pos or b not in pos:
            continue
        x1, y1 = pos[a]; x2, y2 = pos[b]
        ax.annotate("", xy=(x2 - 0.05, y2), xytext=(x1 + 2.25, y1),
                    arrowprops=dict(arrowstyle="->", color="#9ca3af",
                                    lw=1.1, shrinkA=0, shrinkB=0,
                                    connectionstyle="arc3,rad=0.08"))
    ax.set_xlim(-0.3, 3.2 * len(layers) - 0.4)
    ax.set_ylim(0.2, 11.2); ax.axis("off")
    ax.set_title(f"Model DAG — {summary['sources']} sources, "
                 f"{summary['models']} models, {summary['dag_edges']} "
                 "ref()/source() edges\n"
                 "Mehran Fresh Foods (SAMPLE) · dbt-style on SQLite",
                 fontsize=12, fontweight="bold", color=NAVY)
    fig.tight_layout()
    fig.savefig(OUT / "dag_diagram.png", dpi=180)
    plt.close(fig)
    print("wrote outputs/dag_diagram.png")


def test_chart(summary):
    log = json.loads((OUT / "run_log.json").read_text())
    # every test type present in the run gets a bar; a typed list
    # would silently omit a new type while the title counted it
    preferred = ["unique", "not_null", "accepted_values",
                 "relationships", "singular"]
    present = {t["type"] for t in log["tests"]}
    types = [t for t in preferred if t in present] + \
        sorted(present - set(preferred))
    fig, ax = plt.subplots(figsize=(9, 4.6))
    bottom = [0] * len(types)
    for status, colour in (("PASS", TEAL), ("WARN", AMBER), ("FAIL", RED)):
        vals = [sum(1 for t in log["tests"]
                    if t["type"] == ty and t["status"] == status)
                for ty in types]
        ax.bar(types, vals, bottom=bottom, color=colour, label=status)
        for i, (v, b) in enumerate(zip(vals, bottom)):
            if v:
                ax.text(i, b + v / 2, str(v), ha="center", va="center",
                        color="white", fontweight="bold")
        bottom = [b + v for b, v in zip(bottom, vals)]
    ax.set_ylabel("tests")
    ax.set_title(f"Schema + singular tests by type — "
                 f"{summary['tests_total']} tests: "
                 f"{summary['tests_by_status']['PASS']} pass, "
                 f"{summary['tests_by_status']['WARN']} warn, "
                 f"{summary['tests_by_status']['FAIL']} fail (SAMPLE)",
                 fontsize=11, fontweight="bold", color=NAVY)
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "test_results.png", dpi=180)
    plt.close(fig)
    print("wrote outputs/test_results.png")


def daily_chart():
    conn = sqlite3.connect(ROOT / "data" / "processed" / "analytics.db")
    rows = conn.execute("SELECT order_date, net_revenue_pkr "
                        "FROM fct_daily_revenue ORDER BY order_date").fetchall()
    conn.close()
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.plot([r[0] for r in rows], [r[1] / 1000 for r in rows],
            color=NAVY, lw=1.6)
    ax.fill_between(range(len(rows)), [r[1] / 1000 for r in rows],
                    color=TEAL, alpha=0.18)
    ax.set_xticks(range(0, len(rows), 14))
    ax.set_xticklabels([rows[i][0] for i in range(0, len(rows), 14)],
                       rotation=30, ha="left", fontsize=8)
    ax.set_ylabel("net revenue (PKR '000 / day)")
    ax.set_title("fct_daily_revenue — completed-order net revenue by day "
                 "(SAMPLE)", fontsize=11, fontweight="bold", color=NAVY)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "daily_revenue.png", dpi=180)
    plt.close(fig)
    print("wrote outputs/daily_revenue.png")


def main():
    summary = json.loads((OUT / "dbt_summary.json").read_text())
    log = json.loads((OUT / "run_log.json").read_text())
    dag_diagram(summary, log)
    test_chart(summary)
    daily_chart()


if __name__ == "__main__":
    main()
