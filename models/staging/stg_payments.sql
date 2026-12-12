-- config(materialized='view')
-- One row per payment; a re-landed or corrected payment (same
-- payment_id) keeps only its latest version, never double-counts paid.
select payment_id, order_id, method, amount_pkr, paid_at
from (
    select
        cast(payment_id as integer) as payment_id,
        cast(order_id as integer)   as order_id,
        lower(trim(method))         as method,
        cast(amount_pkr as integer) as amount_pkr,
        paid_at,
        row_number() over (
            partition by cast(payment_id as integer)
            order by _loaded_at desc, rowid desc
        ) as _rn
    from {{ source('raw', 'payments') }}
)
where _rn = 1
