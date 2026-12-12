-- config(materialized='view')
-- One row per order line with the line gross computed once, here.
select
    cast(item_id as integer)       as item_id,
    cast(order_id as integer)      as order_id,
    cast(product_id as integer)    as product_id,
    cast(qty as integer)           as qty,
    cast(unit_price_pkr as integer) as unit_price_pkr,
    cast(qty as integer) * cast(unit_price_pkr as integer) as line_gross_pkr
from {{ source('raw', 'order_items') }}
