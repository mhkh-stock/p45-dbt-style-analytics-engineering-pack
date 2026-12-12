# Data — SAMPLE sources (fictional)

**Mehran Fresh Foods, Hyderabad is a fictional business.** Every file
here is generated demo data (`src/generate_data.py`, seed 45) that
mimics what an operational system would land in a raw schema. No real
business, person, phone or email is involved, and this is never
claimed as real client work.

Period: 2026-09-01 → 2026-11-29 (90 days). Freshness is judged at the
reference time 2026-11-30 08:00 (`models/sources.yml`).

## Files

| File | Rows | What it is |
|---|---|---|
| `raw/customers_SAMPLE.csv` | 120 | Customer master (city, segment, signup date) |
| `raw/products_SAMPLE.csv` | 36 | Product master, 6 categories, cost + list price |
| `raw/orders_SAMPLE.csv` | 913 | Initial order load, 1 Sep – 22 Nov 2026 |
| `raw/orders_batch2_SAMPLE.csv` | 78 | Next incremental load: 77 new orders (23–29 Nov) + 1 late correction |
| `raw/order_items_SAMPLE.csv` | 2,779 | Order lines for the initial load |
| `raw/order_items_batch2_SAMPLE.csv` | 211 | Order lines for batch 2 |
| `raw/payments_SAMPLE.csv` | 794 | Payments for the initial load |
| `raw/payments_batch2_SAMPLE.csv` | 67 | Payments for batch 2 (incl. the corrected order) |
| `raw/data_manifest.json` | — | Seed, period, row counts, planted defects |
| `schema.sql` | — | Raw-table DDL as landed |
| `processed/analytics.db` | — | Built SQLite database (generated locally; NOT stored in the repo, rebuilds from scripts) |

Every raw row carries `_loaded_at` (when it landed) so source
freshness can be checked; orders also carry `updated_at` (when the
order last changed), reported as the incremental watermark; the
merge itself compares full rows, so a correction stamped at or
before the watermark is still caught.

## Planted defects (the tests must find these)

- 2 orders on channel `whatsapp` — not in the accepted_values list,
  so that schema test FAILs with 2 failing rows.
- 5 orders with `discount_pct` 35–45 — above the 30% policy cap, so
  the singular discount test WARNs.
- 3 completed orders with no payment row — the singular
  completed-orders-paid test WARNs (it compares paid vs net, so a
  part-payment would warn too).
- `customers` landed 54h before the reference time (freshness WARN);
  `products` 120h before (freshness FAIL). Orders/items/payments are
  12–14h old (PASS).
- Batch 2 contains 1 late correction: an older `pending` order
  re-lands as `completed` with a newer `updated_at`. Raw then holds
  991 order rows for 990 orders; `stg_orders` dedupes to the latest
  version and the incremental merge replaces the fact row.

## Quirks worth knowing

- Money is integer PKR. Net = round(gross × (100 − discount%) / 100),
  defined once in `int_order_totals`; payments use the same rounding,
  so paid ties to net except for the 3 planted unpaid orders
  (PKR 50,165).
- Revenue everywhere means **completed** orders only. Cancelled (64),
  refunded (31) and pending (62) orders stay in `fct_orders` with
  their status, so the fact is complete and the filter is explicit.
- Customer names are `SAMPLE Customer NNN` — deliberately not
  realistic personal data.
