-- config(materialized='incremental', unique_key='order_id')
-- Order fact. Incremental: on later runs only rows whose updated_at is
-- newer than the watermark already in the table are merged in
-- (delete + insert on order_id), so a late correction replaces its old
-- row instead of duplicating it, and re-running the same batch is a
-- no-op. The engine appends the watermark predicate at run time,
-- exactly where dbt's is_incremental() block would sit.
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
