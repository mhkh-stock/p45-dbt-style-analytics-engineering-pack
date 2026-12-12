-- config(materialized='view')
-- Order lines joined to product attributes and line cost. Intermediate
-- models do the joining/reshaping once so marts stay thin.
select
    i.item_id,
    i.order_id,
    i.product_id,
    p.product_name,
    p.category,
    i.qty,
    i.unit_price_pkr,
    i.line_gross_pkr,
    i.qty * p.unit_cost_pkr as line_cost_pkr
from {{ ref('stg_order_items') }} i
join {{ ref('stg_products') }} p
  on p.product_id = i.product_id
