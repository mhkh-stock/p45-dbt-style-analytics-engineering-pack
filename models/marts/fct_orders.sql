-- config(materialized='incremental', unique_key='order_id')
-- Order fact. Incremental: on later runs the engine merges only new
-- or changed rows (delete + insert on order_id, comparing every
-- column with the row already loaded), so a late correction replaces
-- its old row instead of duplicating it -- including one whose
-- updated_at equals or predates the watermark, which a watermark-only
-- merge would silently lose -- and re-running the same batch merges
-- 0 rows. In real dbt this is the is_incremental() merge block.
select
    order_id,
    customer_id,
    order_date,
    status,
    channel,
    discount_pct,
    line_count,
    units,
    gross_pkr,
    discount_pkr,
    net_pkr,
    cost_pkr,
    net_pkr - cost_pkr as margin_pkr,
    paid_pkr,
    updated_at
from {{ ref('int_order_totals') }}
