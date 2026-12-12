-- config(materialized='view')
select
    cast(product_id as integer)    as product_id,
    product_name,
    category,
    cast(unit_cost_pkr as integer) as unit_cost_pkr,
    cast(list_price_pkr as integer) as list_price_pkr
from {{ source('raw', 'products') }}
