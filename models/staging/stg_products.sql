-- config(materialized='view')
-- One row per product; latest landed version wins (see stg_customers).
select product_id, product_name, category, unit_cost_pkr, list_price_pkr
from (
    select
        cast(product_id as integer)    as product_id,
        product_name,
        category,
        cast(unit_cost_pkr as integer) as unit_cost_pkr,
        cast(list_price_pkr as integer) as list_price_pkr,
        row_number() over (
            partition by cast(product_id as integer)
            order by _loaded_at desc, rowid desc
        ) as _rn
    from {{ source('raw', 'products') }}
)
where _rn = 1
