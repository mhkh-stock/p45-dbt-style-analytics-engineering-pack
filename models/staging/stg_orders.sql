-- config(materialized='view')
-- One row per order, cleaned. Raw is append-only, so a late correction
-- lands as a second row for the same order_id: staging keeps only the
-- latest version per order (row_number over updated_at), which is what
-- makes the unique test on order_id pass downstream.
select order_id, customer_id, order_date, status, channel,
       discount_pct, updated_at
from (
    select
        cast(order_id as integer)    as order_id,
        cast(customer_id as integer) as customer_id,
        date(order_date)             as order_date,
        lower(trim(status))          as status,
        lower(trim(channel))         as channel,
        cast(discount_pct as real)   as discount_pct,
        updated_at                   as updated_at,
        row_number() over (
            partition by cast(order_id as integer)
            -- latest version wins; _loaded_at/rowid break an
            -- updated_at tie (same-second correction) deterministically
            order by updated_at desc, _loaded_at desc, rowid desc
        ) as _rn
    from {{ source('raw', 'orders') }}
)
where _rn = 1
