# P45 — Package Note (Fiverr-ready)

**Gig title:** I will rebuild your SQL as dbt-style analytics engineering — layered models, DAG, schema tests, incremental loads, generated docs

**What the client gets:** their reporting SQL rebuilt the
analytics-engineering way, not another pile of scripts: sources
declared with freshness thresholds; staging models that clean one
source each; intermediate models that join and define money once;
thin marts (dimensions + facts) the business actually queries; a
dependency DAG parsed from the model code itself, so lineage can
never drift from reality; schema tests (unique, not_null,
relationships, accepted_values) declared next to the columns they
guard, plus singular SQL tests for their business rules, with
warn/error severities; an incremental fact that merges only
new/changed rows on a unique key — late corrections replace their
old row, re-runs are no-ops, revenue never double-counts; source
freshness checks that catch stale master data before a report uses
it; and documentation generated from the same config that declares
the tests. Delivered as a repo they can re-run themselves, with a
workbook of live-formula KPIs and a PDF report.

**Honest note (in the repo, stated plainly):** this is a sample
delivery on synthetic data — Mehran Fresh Foods, a fictional
retailer, 90 days, 990 orders. Real dbt was NOT installed or run for
the sample: dbt's concepts are reimplemented on SQLite so every
claim is computed and independently re-verified. The skill and the
method are real, the business is not. The sample proves the method
works: 11 models, 17 DAG edges, 52 tests (49 pass, 2 warn, 1 fail —
planted defects found and named), an incremental merge of 78 rows
with a 0-row idempotent re-run, freshness catching 1 stale and 1
failed source, and net revenue PKR 49,581,251 tying exactly between
the order fact and the daily mart. On the client's warehouse the
same models/tests/docs move to real dbt.

## Tiers (Hashir's band)

| Tier | Price | Delivery | Includes |
|---|---|---|---|
| Basic | $20 | 2 days | Layered model rebuild for one subject area (up to ~6 models): sources + staging + marts as SQL files, DAG diagram, unique/not_null tests, generated model docs (CSV/Markdown) |
| Standard | $65 | 4 days | Everything in Basic + intermediate layer, full schema tests (relationships, accepted_values) and singular business-rule tests with severities, source freshness checks, Excel workbook with live-formula KPIs, 3-page PDF report |
| Premium | $140 | 6 days | Everything in Standard + incremental fact(s) with change-detection merge and idempotency proof, a worked run on the client's own warehouse (real dbt project structure ready to connect), run-book (method.md + PDF) so their team can extend it, and 1 revision round |

**What's NOT included:** warehouse/platform setup or migration
(Snowflake/BigQuery account work is scoped separately); orchestration
scheduling (Airflow/Dagster/cron wiring beyond a documented command);
BI dashboard building on top of the marts (a separate service);
fixing the source-system defects the tests find (the test results are
the fix list; source fixes are the client's IT step or a follow-on
order).

**Delivery time note:** counts from the day the client shares read
access (or table extracts) plus the business rules worth testing —
not from order placement. If a source has no reliable updated_at
column, the incremental strategy is agreed before building, not
discovered after.

**Proof this service works:** this repo's SAMPLE — 11 models built in
parsed-DAG order, 52 tests with every non-pass named (1 fail, 2
warn, all planted), incremental merge 913 → 990 orders with a 0-row
re-run, freshness PASS/WARN/FAIL demonstrated, docs generated from
config, a workbook whose live formulas were recalculated in
LibreOffice with zero error values, and a full independent
verification suite passing.
