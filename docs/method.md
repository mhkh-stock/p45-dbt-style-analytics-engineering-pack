# P45 Method — dbt-style analytics engineering, honestly on SQLite

## The honest scope first

Real dbt was **not** installed or run for this SAMPLE delivery. What
runs here is a small engine (`src/engine.py`, ~250 lines) that
reimplements dbt's core concepts on SQLite so every claim in the
delivery can be computed and re-verified end to end:

- `source()` / `ref()` lineage parsed from each model SQL file
- a model DAG built from those refs, topologically sorted, cycle-checked
- materializations: view (staging + enriched lines), table
  (order totals + marts), incremental merge on a unique key
  (the order fact)
- schema tests declared in YAML: unique, not_null, relationships,
  accepted_values — each compiled to SQL and run
- singular tests as SQL files in `tests/` (failing rows = returned rows)
- source freshness from `models/sources.yml` (warn/error thresholds)
- docs/catalogue generated from the YAML config + built relations

On a client warehouse the same models, tests and docs move to real
dbt: the SQL files gain Jinja `{{ config(...) }}` blocks (here written
as `-- config(...)` comments), `ref()`/`source()` stay exactly as they
are, and only the connection profile changes. Nothing in the method
depends on SQLite; SQLite is just where this SAMPLE can prove itself.

## Layers and the rule for each

1. **Sources** (`models/sources.yml`): the 5 raw tables, what they are,
   and how fresh each must be (warn after 24h, error after 72h).
   Raw is append-only and never edited.
2. **Staging** (`models/staging/stg_*.sql`, views): one model per
   source table; rename, cast, normalise case — no business logic.
   Every staging model also dedupes: a late correction or re-landed
   row appears in raw as a second row for the same key, and staging
   keeps only the latest version (`row_number()` over `updated_at`
   for orders, `_loaded_at` for the rest, landing order breaking
   ties), so a resent batch cannot double-count money and the unique
   tests downstream stay meaningful.
3. **Intermediate** (`models/intermediate/int_*.sql`): joins and
   reshaping done once. `int_order_totals` is the single place order
   money is defined (gross, discount, net, cost, paid).
4. **Marts** (`models/marts/`, tables): what the business queries —
   `dim_customers`, `dim_products`, `fct_orders` (incremental),
   `fct_daily_revenue`. Marts stay thin because intermediate did the
   work.

## The incremental fact

`fct_orders` is `materialized='incremental', unique_key='order_id'`.
First run is a full build (913 orders through 22 Nov 2026). When
batch 2 lands (77 new orders for 23–29 Nov + 1 late correction of an
older pending order), the merge takes new/changed rows only — every
column compared with the row already in the table — and applies
delete+insert on `order_id`: 78 rows merged, the correction replaces
its old pending row instead of duplicating it, total 990 orders.
Re-running the same merge merges 0 rows — idempotent, so a retried
pipeline run can never double-count revenue. Change detection is
used instead of a watermark-only predicate (`updated_at` greater
than the max already loaded) because that silently loses a
correction whose `updated_at` equals the watermark or lands out of
order with an older stamp, and merges nothing into an empty table.
The watermark is still reported in the run log. Keys deleted
upstream are removed from the fact by the same merge.

## Tests as code

52 tests: 11 unique, 26 not_null, 6 accepted_values, 5 relationships
(declared per column in `models/schema.yml`), plus 4 singular SQL
tests. Severity matters: `error` fails the build, `warn` reports
without blocking. In the SAMPLE, 49 pass, 2 warn, 1 fails — all three
non-passes are planted defects, named in the report:

- FAIL `accepted_values_stg_orders_channel`: 2 orders arrived on
  channel `whatsapp`, which is not in the accepted list. Either the
  business really sells on WhatsApp (add it to the list, deliberately)
  or those rows are bad data. The test forces that decision.
- WARN `assert_completed_orders_paid`: 3 completed orders are not
  paid in full (here: no payment row; part-payments fail it too).
- WARN `assert_discount_within_policy`: 5 orders exceed the 30%
  discount cap.

A test suite that is 100% green on day one usually means the tests
are too weak. These three are the fix list.

## Freshness

Each source declares `loaded_at_field: _loaded_at` and thresholds.
An empty source or a load stamp in the future is a FAIL, never a
crash or a silent pass. Judged at the SAMPLE reference time
(2026-11-30 08:00): orders,
order_items and payments are 12–14h old (PASS); customers is 54h old
(WARN); products is 120h old (FAIL). Stale master data is how a
report quietly prices products from last week — freshness makes it
loud before the report runs.

## Docs that cannot drift

`outputs/model_docs_SAMPLE.md` and the model catalogue (CSV/JSON) are
generated from `models/schema.yml` + the built relations (columns,
row counts, test counts, dependencies). Edit the YAML description,
re-run, and the docs match the code again. Hand-written docs rot;
generated docs cannot.

## Run-book

```
python3 src/run_all.py            # SAMPLE data, from scratch + checks
python3 src/run_all.py --client   # skip SAMPLE generation
```

Steps: generate_data → run_models (load, build DAG, incremental,
tests, freshness, docs) → analysis (summary JSON) → charts →
workbook → LibreOffice recalc → report PDF → method PDF → checks.
`src/checks.py` independently recomputes revenue from the raw CSVs,
re-parses the DAG from the SQL files, re-derives every declared
test's failing-row count with its own SQL, recalculates the workbook
in LibreOffice, and compares — the build does not grade its own
homework. `--client` runs the generic invariants only (tie-outs,
re-derived tests, DAG, workbook), not the SAMPLE's planted numbers.

## Limits, stated plainly

- This is dbt's method, not dbt: no Jinja macros, no snapshots
  (SCD2), no exposures/metrics layer, no `dbt docs serve` site.
  Those are the real-dbt upgrade path on a client warehouse.
- Incremental here is delete+insert on one key with full-row change
  detection. It needs a stable unique key; a source whose rows
  change meaning without changing values needs a full refresh.
- Tests prove the rules that were declared. A wrong rule passes
  happily; choosing the rules is the analytics-engineering judgement
  this pack demonstrates, not automates away.
- SAMPLE data is fictional (Mehran Fresh Foods). Numbers prove the
  method, never a real business result.
