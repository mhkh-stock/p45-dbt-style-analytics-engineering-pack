-- config(materialized='table')
-- One row per order: gross, discount, net, cost and what was actually
-- paid. The single place order money is defined.
select
    o.order_id,
    o.customer_id,
    o.order_date,
    o.status,
    o.channel,
    o.discount_pct,
    o.updated_at,
    count(i.item_id)                       as line_count,
    sum(i.qty)                             as units,
    sum(i.line_gross_pkr)                  as gross_pkr,
    sum(i.line_gross_pkr)
      - cast(round(sum(i.line_gross_pkr) * (100 - o.discount_pct) / 100.0)
             as integer)                   as discount_pkr,
    cast(round(sum(i.line_gross_pkr) * (100 - o.discount_pct) / 100.0)
         as integer)                       as net_pkr,
    sum(i.line_cost_pkr)                   as cost_pkr,
    coalesce(pay.paid_pkr, 0)              as paid_pkr
from {{ ref('stg_orders') }} o
join {{ ref('int_order_items_enriched') }} i
  on i.order_id = o.order_id
left join (
    select order_id, sum(amount_pkr) as paid_pkr
    from {{ ref('stg_payments') }}
    group by order_id
) pay on pay.order_id = o.order_id
group by o.order_id, o.customer_id, o.order_date, o.status, o.channel,
         o.discount_pct, o.updated_at, pay.paid_pkr
