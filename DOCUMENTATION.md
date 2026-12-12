# P45 — dbt-Style Analytics Engineering Pack: Full Documentation

I am Muhammad Hashir. I built this project as a SAMPLE delivery. It
rebuilds reporting SQL the analytics-engineering way.

Mehran Fresh Foods, Hyderabad is a fictional business. The orders are
demo data. No real business, person, phone, or email is involved. I do
not claim this as real client work. The method is the real product.

One honest note first. Real dbt was NOT installed or run for this
sample. I reimplemented dbt's core concepts on SQLite in
`src/engine.py`. That way every claim here is computed and can be
checked again. On a client warehouse, the same models, tests, and docs
move to real dbt. Only the connection profile changes.

Every number in this document comes from the code, the SAMPLE data, or
the outputs in this repo. I checked each number before writing it.

## 1. Overview

I built 11 models from 5 sources. The layers are 5 staging models, 2
intermediate models, and 4 marts. Lineage has 17 edges. I parse those
edges from the `ref()` and `source()` calls in the model SQL. I never
draw lineage by hand.

The pack also has 52 data tests, source freshness checks, an
incremental order fact, and generated documentation. The SAMPLE period
is 2026-09-01 to 2026-11-29. That is 90 days and 990 orders after the
incremental merge.

The headline proof is simple. Net revenue is PKR 49,581,251. It ties
exactly between `fct_orders` and `fct_daily_revenue`. The incremental
merge took 78 rows, then a re-run merged 0 rows. So a retried pipeline
cannot double-count revenue.

I used Python 3.12, SQL on SQLite, YAML for model and test config,
Excel with live formulas, matplotlib for charts, and reportlab for the
PDF report. The pinned versions are in `requirements.txt`. Real dbt
is not a dependency.

## 2. Business problem

Many businesses have reporting SQL that nobody dares touch. Scripts
depend on scripts. Nobody knows the order. Nobody knows what breaks
if one table changes. Bad data lands quietly. Reports use stale
master data. A re-run double-counts revenue. Docs describe a system
that no longer exists.

The business question is direct. Can this pile of scripts become
proper analytics engineering? Layered models. A dependency graph.
Tests that catch bad data. Incremental loads that do not double-count.
Docs that stay true.

This pack answers that question end to end on SAMPLE data. Each model
is one SQL file. Tests sit next to the columns they guard. Freshness
is checked before reports run. Docs are generated from the same YAML
that declares the tests.

## 3. What it delivers

I deliver a re-runnable analytics-engineering project. It is not
another report.

Sources are declared in `models/sources.yml`, with freshness
thresholds. Staging models clean one source each. Intermediate models
join once and define order money once. Marts stay thin. The business
queries the marts.

The engine parses lineage, builds the DAG, sorts the build order, and
checks for cycles. It materializes views, tables, and one incremental
fact. It compiles the YAML tests to SQL and runs them. It runs the
singular SQL tests. It checks source freshness. It generates the
model catalogue and docs.

The deliverables are the model SQL, the generated docs catalogue, the
DAG diagram, a live-formula Excel workbook, and a 3-page PDF report.
The repo also holds the SAMPLE sources, the tests, the run log, and
the checks.

## 4. Data

All data is SAMPLE data. I generated it with seed 45 in
`src/generate_data.py`. That script is for the sample only. I do not
run it on a real client. Customer names are `SAMPLE Customer NNN` on
purpose. They are not realistic personal data.

| File | Rows | What it holds |
|---|---:|---|
| `data/raw/customers_SAMPLE.csv` | 120 | Customer master: city, segment, signup date |
| `data/raw/products_SAMPLE.csv` | 36 | Product master, 6 categories, cost and list price |
| `data/raw/orders_SAMPLE.csv` | 913 | Initial order load, 2026-09-01 to 2026-11-22 |
| `data/raw/orders_batch2_SAMPLE.csv` | 78 | 77 new orders plus 1 late correction |
| `data/raw/order_items_SAMPLE.csv` | 2,779 | Order lines for the initial load |
| `data/raw/order_items_batch2_SAMPLE.csv` | 211 | Order lines for batch 2 |
| `data/raw/payments_SAMPLE.csv` | 794 | Payments for the initial load |
| `data/raw/payments_batch2_SAMPLE.csv` | 67 | Payments for batch 2 |
| `data/raw/data_manifest.json` | — | Seed, period, row counts, planted defects |

After batch 2, raw holds 991 order rows, 2,990 order items, 861
payments, 120 customers, and 36 products. Raw holds 991 order rows
for 990 orders. The extra row is the late correction. Staging dedupes
it to the latest version.

Every raw row carries `_loaded_at`. That is when it landed. Freshness
uses that field. Orders also carry `updated_at`. That is when the
order last changed. The run log reports it as the watermark. The
merge itself compares full rows, so it does not depend on the
watermark alone.

I planted defects in the SAMPLE on purpose. Two orders use channel
`whatsapp`, which is not in the accepted list. Five orders have
discounts of 35% to 45%, above the 30% policy cap. Three completed
orders have no payment. Customers landed 54 hours before the
reference time. Products landed 120 hours before it. Batch 2 carries
1 late correction, from pending to completed. The tests must find
these. A test suite that is fully green on day one is usually too
weak.

Money is integer PKR. Revenue means completed orders only. Cancelled,
refunded, and pending orders stay in `fct_orders` with their status.
The fact stays complete. The filter stays explicit.

## 5. Architecture / pipeline

The pipeline has clear layers. Each layer has one job.

```text
raw sources (5)
    |
    +-- freshness check (warn 24h, error 72h)
    v
stg_* staging views (5)      clean + dedupe, one source each
    v
int_* intermediate (2)       join once, define order money once
    v
dim_ / fct_ marts (4)        what the business queries
    |
    +-- 52 tests (YAML schema tests + singular SQL tests)
    +-- generated docs catalogue
    v
Workbook + PDF report + DAG diagram + charts
```

`src/run_models.py` drives the build. It loads the initial CSVs. It
builds the DAG in parsed order. It lands batch 2 and merges the
incremental fact. It re-runs the same merge to prove idempotency. It
runs the tests and freshness checks. It generates the docs.

`src/engine.py` is the dbt-style engine. It is 364 lines. It parses
the `-- config(...)` comment in each model file. It parses `ref()` and
`source()` for lineage. It topologically sorts the models and checks
for cycles. It materializes views, tables, and the incremental merge.
It compiles and runs the tests. It checks freshness.

`src/analysis.py` reads the built marts and writes
`outputs/dbt_summary.json`. `src/build_charts.py` makes the DAG
diagram and 2 charts. `src/build_workbook.py` builds the workbook.
`src/recalc.py` recalculates it in LibreOffice.
`src/build_report.py` builds the PDF report. `src/build_method.py`
renders `docs/method.md` as a PDF.

`src/run_all.py` runs every step in order and ends with the checks.
With `--client`, it skips SAMPLE generation. The checks then run the
generic invariants only, not the SAMPLE's planted numbers.

## 6. Database design

Raw tables are declared in `data/schema.sql`. There are 5 raw tables:
`raw_orders`, `raw_order_items`, `raw_payments`, `raw_customers`, and
`raw_products`. Raw is append-only. Batch 2 rows are inserted, never
updated. A late correction lands as a second row for the same key.
Staging keeps the latest version.

Model DDL is not in `schema.sql`. Each model is a SQL file under
`models/`. The engine materializes it as a view, a table, or an
incremental merge.

| Model | Layer | Materialization | Rows | Depends on |
|---|---|---|---:|---|
| `stg_customers` | staging | view | 120 | `raw.customers` |
| `stg_order_items` | staging | view | 2,990 | `raw.order_items` |
| `stg_orders` | staging | view | 990 | `raw.orders` |
| `stg_payments` | staging | view | 861 | `raw.payments` |
| `stg_products` | staging | view | 36 | `raw.products` |
| `int_order_items_enriched` | intermediate | view | 2,990 | `stg_order_items`, `stg_products` |
| `int_order_totals` | intermediate | table | 990 | `stg_orders`, `int_order_items_enriched`, `stg_payments` |
| `dim_customers` | marts | table | 120 | `stg_customers`, `int_order_totals` |
| `dim_products` | marts | table | 36 | `stg_products`, `int_order_items_enriched`, `int_order_totals` |
| `fct_orders` | marts | incremental | 990 | `int_order_totals` |
| `fct_daily_revenue` | marts | table | 90 | `fct_orders` |

Row counts are the final counts after batch 2. The build order is
`stg_customers`, `stg_order_items`, `stg_orders`, `stg_payments`,
`stg_products`, `int_order_items_enriched`, `int_order_totals`,
`dim_customers`, `dim_products`, `fct_orders`, then
`fct_daily_revenue`. The engine derives that order from the parsed
refs. The 17 lineage edges are listed in
`outputs/lineage_edges_SAMPLE.csv`.

The built database is `data/processed/analytics.db`. It is generated
locally. It is not stored in the repo. The scripts rebuild it.

## 7. Transformation & analysis logic

Staging cleans one source each. It renames, casts, and normalises
case. It holds no business logic. Every staging model also dedupes.
It keeps only the latest version per key, using `row_number()`. For
orders, the latest `updated_at` wins. For the rest, the latest
`_loaded_at` wins. Landing order breaks ties. So a resent batch
cannot double-count money.

`stg_order_items` computes line gross once. That is quantity times
unit price. `int_order_items_enriched` joins lines to product
attributes and adds line cost.

`int_order_totals` is the single place order money is defined. It
gives one row per order. It computes line count, units, gross,
discount, net, cost, and paid. Net is gross times (100 minus discount
percent) divided by 100, rounded to whole rupees. Discount is gross
minus net. An order with no lines still stays in the fact with zero
money. I use a left join so it is never silently dropped.

`dim_customers` holds lifetime completed-order totals per customer.
`dim_products` holds units and gross sold on completed orders.
`fct_orders` is the incremental order fact. It adds margin, which is
net minus cost. `fct_daily_revenue` rolls completed orders up to one
row per day.

The incremental merge works in a strict way. The first build loads
913 orders. Batch 2 then lands 78 order rows. Of those, 77 are new
orders and 1 is a late correction. The merge compares every column
against the row already loaded. It takes new and changed rows only.
It applies delete plus insert on `order_id`. It merged 78 rows. The
correction replaced its old pending row. The total became 990 orders.
Re-running the same merge merged 0 rows. Keys deleted upstream are
removed by the same merge. The reported watermark is
2026-11-22 21:51:00.

I use full-row change detection instead of a watermark-only rule. A
watermark-only merge loses a correction stamped at or before the
watermark. It also merges nothing into an empty table. Full-row
comparison catches both cases.

Tests are code. `models/schema.yml` declares unique, not_null,
relationships, and accepted_values tests next to their columns.
`tests/` holds 4 singular SQL tests. A singular test fails on the
rows it returns. Severity matters. Error fails the build. Warn
reports without blocking.

Freshness uses `models/sources.yml`. Each source warns after 24 hours
and errors after 72 hours. I judge freshness at the SAMPLE reference
time, 2026-11-30 08:00. An empty source or a future load stamp is a
fail, never a silent pass.

Docs are generated, not written. The catalogue and
`outputs/model_docs_SAMPLE.md` come from `models/schema.yml` plus the
built relations. Edit the YAML, re-run, and the docs match the code
again.

`sql/analysis_queries.sql` holds 10 queries. They cover the tie-out,
status and channel mix, category gross, top customers, best days,
unpaid orders, discount breaches, freshness, and margin by month.

## 8. Outputs

| Output | What it is |
|---|---|
| `outputs/dbt_workbook_SAMPLE.xlsx` | The deliverable workbook, 7 sheets, live formulas |
| `outputs/dbt_report_SAMPLE.pdf` | The deliverable 3-page report |
| `outputs/dag_diagram.png` | Model DAG: 5 sources to marts, 17 edges |
| `outputs/test_results.png` | Tests by type and status |
| `outputs/daily_revenue.png` | Daily net revenue from the mart |
| `outputs/test_results_SAMPLE.csv` | All 52 test results with severity and failing rows |
| `outputs/freshness_SAMPLE.csv` | Source freshness: age, thresholds, status |
| `outputs/lineage_edges_SAMPLE.csv` | All 17 DAG edges as data |
| `outputs/model_catalogue_SAMPLE.csv` / `.json` | Generated catalogue: 11 models, columns, deps, tests, rows |
| `outputs/model_docs_SAMPLE.md` | Generated model docs |
| `outputs/dbt_summary.json` | Machine-readable headline numbers |
| `outputs/run_log.json` | Build order, phase log, tests, freshness |
| `docs/method.md` + `docs/method.pdf` | The run-book |

The workbook sheets are Overview, Models, Tests, Lineage, Freshness,
DailyRevenue, and Method. Overview KPIs are live formulas. The Tests
sheet holds all 52 tests. DailyRevenue holds 90 days. The workbook
uses the `_xlfn.` prefix for MAXIFS so LibreOffice calculates it
correctly.

## 9. Data-quality checks

There are two levels of checks. The first level is the 52 data tests
inside the project. The second level is my verification suite.

The 52 tests break down as 11 unique, 26 not_null, 6 accepted_values,
5 relationships, and 4 singular tests. The result is 49 pass, 2 warn,
and 1 fail. The 3 non-passes are the planted defects.

The fail is `accepted_values_stg_orders_channel`. Two orders arrived
on channel `whatsapp`. The accepted list is store, web, app, and
phone. Either the business really sells on WhatsApp, or those rows
are bad data. The test forces that decision.

The first warn is `assert_completed_orders_paid`. Three completed
orders are not paid in full. Here they have no payment row. A
part-payment would warn too. The second warn is
`assert_discount_within_policy`. Five orders exceed the 30% discount
cap. The other 2 singular tests pass. They check for negative revenue
and valid amounts.

Freshness gives 3 pass, 1 warn, and 1 fail. Orders and order items
are 12 hours old. Payments are 14 hours old. Customers are 54 hours
old, so they warn. Products are 120 hours old, so they fail. Stale
master data is caught before a report quietly uses it.

`src/checks.py` is the verification suite. I ran it on this SAMPLE. It
passed all 2,850 checks. It prints `ALL CHECKS PASSED (2850 checks)`.
The checks recompute revenue from the raw CSVs without SQL. They
re-parse the DAG from the model files. They re-derive every test
result with their own SQL. They recalculate the workbook in
LibreOffice. The build does not grade its own homework.

## 10. How to run

1. Install the pinned tools: `pip install -r requirements.txt`.
2. Rebuild the SAMPLE and run every check: `python3 src/run_all.py`.
3. Open `outputs/dbt_workbook_SAMPLE.xlsx` and
   `outputs/dbt_report_SAMPLE.pdf`.
4. Read `outputs/model_docs_SAMPLE.md` for the generated model docs.
5. For a real client, put client-shaped CSVs in `data/raw/` and run
   `python3 src/run_all.py --client`.

The recalculation step needs LibreOffice. Everything else is Python,
SQL, and YAML. On a client warehouse, the models move to real dbt. The
SQL files gain Jinja config blocks. The `ref()` and `source()` calls
stay as they are. Only the connection profile changes. The SAMPLE
labels in the workbook and report are renamed as part of a client
delivery.

## 11. Results

All results below are SAMPLE results. They prove the method. They are
not a real business result.

The marts tie out. There are 990 orders in total. Completed orders are
833. Cancelled are 64. Pending are 62. Refunded are 31. Completed
units are 16,256. Gross is PKR 53,287,898. Discounts are
PKR 3,706,647. Net revenue is PKR 49,581,251. Margin is
PKR 8,934,161, which is 18.0% of net.

Net revenue is identical in `fct_orders` and `fct_daily_revenue`. The
daily mart has 90 rows. Paid on completed orders is PKR 49,531,086.
The gap to net revenue is PKR 50,165. That is exactly the 3 planted
unpaid orders. Nothing is unexplained.

The top category is Frozen, with gross of PKR 10,969,223. All 120
customers ordered. Completed orders by channel are 398 store, 153
phone, 144 app, 136 web, and 2 whatsapp. Those 2 whatsapp orders are
the planted test failure.

The incremental proof holds in 3 phases. Phase 1 built 913 orders.
Phase 2 merged 78 rows and reached 990. Phase 3 re-ran the same merge
and merged 0 rows. The run log records each phase.

The test result is 49 pass, 2 warn, and 1 fail, out of 52. Freshness
is 3 pass, 1 warn, and 1 fail, out of 5 sources. The non-passes are
the point. They are named, counted, and left visible as the fix list.

## 12. Limitations & honest notes

The business is fictional. The data is SAMPLE data. The numbers prove
the method only.

Real dbt was NOT installed or run. This is dbt's method, not dbt.
There are no Jinja macros. There are no snapshots for slowly changing
dimensions. There is no metrics layer and no docs site. Those are the
real-dbt upgrade path on a client warehouse.

The incremental merge is delete plus insert on one key, with full-row
change detection. It needs a stable unique key. A source that changes
meaning without changing values still needs a full refresh.

Tests prove the declared rules. They do not prove the rules are the
right ones. A wrong rule passes happily. Choosing the rules is the
judgement this pack shows. It does not automate that judgement away.

This pack does not set up a warehouse or migrate one. It does not wire
orchestration scheduling beyond a documented command. It does not
build a BI dashboard on top of the marts. It does not fix the source
defects the tests find. The test results are the fix list. Source
fixes are the client's step, or a follow-on order.

## 13. File structure

```text
p45-dbt-style-analytics-engineering-pack/
├── README.md                 Short version of this document
├── DOCUMENTATION.md          This file
├── PACKAGE-NOTE.md           Service note and tiers
├── LICENSE
├── requirements.txt          Pinned Python versions
├── data/
│   ├── README.md             Data inventory and planted defects
│   ├── schema.sql            Raw source DDL as landed
│   ├── raw/
│   │   ├── customers_SAMPLE.csv            120 rows
│   │   ├── products_SAMPLE.csv             36 rows
│   │   ├── orders_SAMPLE.csv               913 rows
│   │   ├── orders_batch2_SAMPLE.csv        78 rows
│   │   ├── order_items_SAMPLE.csv          2,779 rows
│   │   ├── order_items_batch2_SAMPLE.csv   211 rows
│   │   ├── payments_SAMPLE.csv             794 rows
│   │   ├── payments_batch2_SAMPLE.csv      67 rows
│   │   └── data_manifest.json              Seed and planted defects
│   └── processed/
│       └── analytics.db      Built locally, not in the repo
├── models/
│   ├── sources.yml           5 sources, freshness thresholds
│   ├── schema.yml            Model docs + schema tests
│   ├── staging/              5 stg_* views, one per source
│   ├── intermediate/         2 int_* models, money defined once
│   └── marts/                dim_customers, dim_products,
│                             fct_orders, fct_daily_revenue
├── tests/                    4 singular SQL tests
├── docs/
│   ├── method.md             Run-book
│   └── method.pdf            Run-book as PDF
├── sql/
│   └── analysis_queries.sql  10 queries on the built database
├── src/
│   ├── generate_data.py      Makes the SAMPLE files, seed 45
│   ├── engine.py             DAG, materialize, tests, freshness
│   ├── run_models.py         Load, build, merge, test, docs
│   ├── analysis.py           Headlines to summary JSON
│   ├── build_charts.py       DAG diagram + 2 charts
│   ├── build_workbook.py     7-sheet live-formula workbook
│   ├── recalc.py             LibreOffice recalculation
│   ├── build_report.py       3-page PDF report
│   ├── build_method.py       method.md to PDF
│   ├── checks.py             2,850 independent checks
│   └── run_all.py            One-command rebuild + checks
└── outputs/
    ├── dbt_workbook_SAMPLE.xlsx
    ├── dbt_report_SAMPLE.pdf
    ├── dag_diagram.png
    ├── test_results.png
    ├── daily_revenue.png
    ├── test_results_SAMPLE.csv
    ├── freshness_SAMPLE.csv
    ├── lineage_edges_SAMPLE.csv
    ├── model_catalogue_SAMPLE.csv
    ├── model_catalogue_SAMPLE.json
    ├── model_docs_SAMPLE.md
    ├── dbt_summary.json
    └── run_log.json
```

I left `README.md` untouched when adding this file. That is the whole
project. Eleven models, one parsed DAG, 52 tests with every non-pass
named, an incremental fact that cannot double-count, and docs that
cannot drift from the code.
