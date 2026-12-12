-- config(materialized='table')
-- Product dimension with units and gross sold on completed orders.
select
    p.product_id,
    p.product_name,
    p.category,
    p.unit_cost_pkr,
    p.list_price_pkr,
    coalesce(sum(case when t.status = 'completed' then i.qty end), 0)
                                                   as units_sold,
    coalesce(sum(case when t.status = 'completed'
                      then i.line_gross_pkr end), 0) as gross_sold_pkr
from {{ ref('stg_products') }} p
left join {{ ref('int_order_items_enriched') }} i
  on i.product_id = p.product_id
left join {{ ref('int_order_totals') }} t
  on t.order_id = i.order_id
group by p.product_id, p.product_name, p.category,
         p.unit_cost_pkr, p.list_price_pkr
