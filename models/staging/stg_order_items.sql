-- config(materialized='view')
-- One row per order line with the line gross computed once, here.
-- A re-landed line (same item_id) keeps only its latest version, so a
-- resent batch cannot double-count gross.
select item_id, order_id, product_id, qty, unit_price_pkr,
       line_gross_pkr
from (
    select
        cast(item_id as integer)        as item_id,
        cast(order_id as integer)       as order_id,
        cast(product_id as integer)     as product_id,
        cast(qty as integer)            as qty,
        cast(unit_price_pkr as integer) as unit_price_pkr,
        cast(qty as integer) * cast(unit_price_pkr as integer)
                                        as line_gross_pkr,
        row_number() over (
            partition by cast(item_id as integer)
            order by _loaded_at desc, rowid desc
        ) as _rn
    from {{ source('raw', 'order_items') }}
)
where _rn = 1
