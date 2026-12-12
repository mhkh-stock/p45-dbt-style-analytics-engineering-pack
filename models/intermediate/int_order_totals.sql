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
    coalesce(sum(i.qty), 0)                as units,
    coalesce(sum(i.line_gross_pkr), 0)     as gross_pkr,
    coalesce(sum(i.line_gross_pkr), 0)
      - cast(round(coalesce(sum(i.line_gross_pkr), 0)
                   * (100 - o.discount_pct) / 100.0)
             as integer)                   as discount_pkr,
    cast(round(coalesce(sum(i.line_gross_pkr), 0)
               * (100 - o.discount_pct) / 100.0)
         as integer)                       as net_pkr,
    coalesce(sum(i.line_cost_pkr), 0)      as cost_pkr,
    coalesce(pay.paid_pkr, 0)              as paid_pkr
from {{ ref('stg_orders') }} o
-- LEFT join: an order with no lines yet (e.g. just placed) still
-- belongs in the fact with zero money, never silently dropped
left join {{ ref('int_order_items_enriched') }} i
  on i.order_id = o.order_id
left join (
    select order_id, sum(amount_pkr) as paid_pkr
    from {{ ref('stg_payments') }}
    group by order_id
) pay on pay.order_id = o.order_id
group by o.order_id, o.customer_id, o.order_date, o.status, o.channel,
         o.discount_pct, o.updated_at, pay.paid_pkr
