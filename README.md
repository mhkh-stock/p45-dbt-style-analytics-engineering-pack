# P45 — dbt-Style Analytics Engineering Pack: models, DAG, tests and an incremental fact you can prove

**Client (SAMPLE):** Mehran Fresh Foods, Hyderabad — fictional food
retailer · **Period:** Tue 2026-09-01 → Sun 2026-11-29, 90 days ·
**Built:** 5 sources → 11 models (5 staging + 2 intermediate + 4 marts),
17 lineage edges, 52 tests · **Status: SAMPLE delivery on DEMO data**
**Tools:** Python · SQL (SQLite) · YAML model/test config · Excel
(live formulas) · reportlab · matplotlib
**Deliverable:** `outputs/dbt_workbook_SAMPLE.xlsx` +
`outputs/dbt_report_SAMPLE.pdf` + model SQL + generated docs catalogue
+ DAG diagram — an analytics-engineering project, not another report

> ⚠️ **What this is and is not.** Mehran Fresh Foods is a fictional
> business and the 990 orders are demo data, generated to show the
> method. No real business, person, phone or email is involved, and
> this is never claimed as real client work. **Real dbt was NOT installed or run**:
> dbt's concepts — `ref()`/`source()` lineage, a
> model DAG, materializations, YAML schema tests, singular tests,
> source freshness, generated docs — are reimplemented on SQLite in
> `src/engine.py` so every claim below is computed and re-verifiable.
> On a client warehouse the same models, tests and docs move to real
> dbt with only the connection profile changed.

## Business question it answers

> "Our SQL is a pile of scripts nobody dares touch. Can you rebuild it
> as proper analytics engineering — layered models, a dependency
> graph, tests that catch bad data, incremental loads that don't
> double-count, and docs that stay true?"

This delivery answers it with the dbt way of working, proven end to
end on SAMPLE data: every model one SQL file, lineage parsed from the
code (never drawn by hand), tests declared next to the columns they
guard, an incremental fact that merges only new/changed rows, source
freshness checked before reports run, and docs generated from the
same YAML that declares the tests.

## Findings (computed from the SAMPLE warehouse)

- **11 models, 17 DAG edges**: 5 sources → `stg_*` staging views →
  `int_*` intermediate → `dim_customers`, `dim_products`, `fct_orders`,
  `fct_daily_revenue`. Build order is topologically sorted from the
  parsed `ref()`/`source()` calls and cycle-checked.
- **52 tests: 49 pass, 2 warn, 1 fail** — and the non-passes are the
  point. FAIL: `accepted_values_stg_orders_channel` (2 orders on
  channel `whatsapp`, not in the accepted list — a decision the test
  forces). WARN: 3 completed orders with no payment; 5 orders above
  the 30% discount cap. Planted defects, found and named, not hidden.
- **Incremental fact proven**: `fct_orders` built 913 orders, then
  batch 2 landed 78 order rows (77 new + 1 late correction of a
  pending order). The merge took new/changed rows only (every
  column compared with the row already loaded, so a correction at
  or before the `updated_at` watermark is still caught), merged 78
  by delete+insert on `order_id` (the correction replaced its old
  row), total **990** orders.
  Re-running the same merge merged **0 rows** — idempotent, so a
  retried pipeline cannot double-count revenue.
- **Freshness**: judged at 2026-11-30 08:00 against warn 24h / error
  72h — orders, items, payments PASS (12–14h old); customers WARN
  (54h); products FAIL (120h). Stale master data caught before a
  report quietly uses it.
- **The marts tie out**: 833 completed orders, 16,256 units, gross
  PKR 53,287,898, discounts PKR 3,706,647, net revenue
  **PKR 49,581,251** — identical in `fct_orders` and
  `fct_daily_revenue` (90 days); margin PKR 8,934,161 (18.0% of net);
  top category Frozen (PKR 10,969,223 gross); all 120 customers
  ordered. Paid PKR 49,531,086 — the PKR 50,165 gap is exactly the
  3 planted unpaid orders the warn test names.
- **Docs generated, not written**: model catalogue (CSV/JSON) and
  `model_docs_SAMPLE.md` come from `models/schema.yml` + the built
  relations, so they cannot drift from the code.

## The method (plainly stated)

**Layer:** staging cleans one source each (and dedupes re-landed /
corrected rows to the latest version per key); intermediate joins and
defines order money once; marts stay thin. **Parse, don't draw:**
lineage comes from `ref()`/`source()` in the SQL files. **Test as
code:** unique / not_null / relationships / accepted_values in YAML,
singular business rules as SQL files, severity warn vs error.
**Merge incrementally:** new/changed-row detection + delete+insert
on the unique key (watermark reported, not trusted alone).
**Check freshness** before trusting a source. **Generate docs** from
the config. **Verify:** `src/checks.py` recomputes revenue from the
raw CSVs without SQL, re-parses the DAG, re-derives every test
result, and recalculates the workbook in LibreOffice.

**Limits, stated upfront:** this is dbt's method, not dbt — no Jinja
macros, snapshots (SCD2), metrics layer or docs site; those are the
real-dbt upgrade path. The merge compares full rows, so it does not
depend on a reliable `updated_at` alone, but a source that changes
meaning without changing values still needs a full refresh. Tests
prove the declared rules, not that the rules are the right ones.
`--client` rebuilds from client-shaped CSVs and runs the generic
checks; the SAMPLE labels in the workbook/report are renamed as part
of a client delivery.

## What is inside

| File | What it does |
|---|---|
| `outputs/dbt_workbook_SAMPLE.xlsx` | The deliverable: Overview (live-formula KPIs) + Models + Tests (52) + Lineage + Freshness + DailyRevenue (90 days) + Method |
| `outputs/dbt_report_SAMPLE.pdf` | The deliverable: 3-page report — DAG, test results, incremental + freshness, marts |
| `outputs/dag_diagram.png` | Model DAG: 5 sources → staging → intermediate → marts, 17 edges |
| `outputs/test_results.png` / `daily_revenue.png` | Tests by type/status; daily net revenue from the mart |
| `outputs/test_results_SAMPLE.csv` | All 52 test results with severity and failing-row counts |
| `outputs/freshness_SAMPLE.csv` | Source freshness: age, thresholds, status |
| `outputs/lineage_edges_SAMPLE.csv` | All 17 DAG edges as data |
| `outputs/model_catalogue_SAMPLE.csv` / `.json` | Generated docs catalogue: 11 models, columns, deps, tests, rows |
| `outputs/model_docs_SAMPLE.md` | Generated model docs (edit the YAML, not this file) |
| `outputs/dbt_summary.json` | Machine-readable headline numbers — every other file reads it |
| `outputs/run_log.json` | Build order, phase log (initial/incremental/idempotent), tests, freshness |
| `models/staging/stg_*.sql` (5) | Staging views, one per source; `stg_orders` dedupes corrections |
| `models/intermediate/int_*.sql` (2) | Enriched lines; order totals (money defined once) |
| `models/marts/*.sql` (4) | `dim_customers`, `dim_products`, `fct_orders` (incremental), `fct_daily_revenue` |
| `models/sources.yml` / `schema.yml` | Source freshness config; model docs + schema tests |
| `tests/*.sql` (4) | Singular tests: negative revenue, completed paid in full, discount cap, valid amounts |
| `data/raw/*_SAMPLE.csv` | SAMPLE sources + batch-2 incremental files (see `data/README.md`) |
| `data/processed/analytics.db` | Built database (SQLite — generated locally; NOT stored in the repo) |
| `data/schema.sql` | Raw source DDL as landed |
| `sql/analysis_queries.sql` | 10 queries: tie-out, mixes, top customers, freshness, margin |
| `docs/method.md` + `docs/method.pdf` | Run-book: layers, incremental, tests, freshness, limits |
| `src/generate_data.py` | Makes the SAMPLE files (seed 45; NOT run on a real client) |
| `src/engine.py` | The dbt-style engine: parse refs, DAG, materialize, tests, freshness |
| `src/run_models.py` | Load → build DAG → batch-2 merge → idempotent re-run → tests/docs |
| `src/analysis.py` | Headlines → summary JSON |
| `src/build_charts.py` | DAG diagram + test + daily-revenue charts |
| `src/build_workbook.py` | Workbook: 7 sheets, live formulas incl. `_xlfn.` MAXIFS |
| `src/recalc.py` | Recalculates the workbook in LibreOffice (headless) |
| `src/build_report.py` / `build_method.py` | Report PDF; method.md → PDF |
| `src/checks.py` | Verification suite — independent recompute incl. LibreOffice recalc |
| `src/run_all.py` | One-command rebuild + checks (`--client` skips SAMPLE generation) |
| `requirements.txt` | Pinned: `openpyxl==3.1.2`, `reportlab==5.0.1`, `matplotlib==3.8.4`, `numpy==1.26.4`, `PyYAML==6.0.2` (Python 3.12) |

## How it fits together

```
raw sources ──▶ stg_* (views, dedupe) ──▶ int_* (join, money once) ──▶ dim_/fct_ marts
     │                  ▲                        ▲                          ▲
     └─ freshness ──────┴──── ref()/source() parsed from every model file ──┘
                                        │
              DAG order ──▶ build ──▶ incremental merge ──▶ 52 tests ──▶ docs
```

## Rebuild

```
python3 src/run_all.py
```
