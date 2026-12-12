-- config(materialized='table')
-- Customer dimension with lifetime completed-order totals.
select
    c.customer_id,
    c.customer_name,
    c.city,
    c.segment,
    c.signed_up_on,
    count(t.order_id)                              as completed_orders,
    coalesce(sum(t.net_pkr), 0)                    as lifetime_net_pkr,
    max(t.order_date)                              as last_order_date
from {{ ref('stg_customers') }} c
left join {{ ref('int_order_totals') }} t
  on t.customer_id = c.customer_id and t.status = 'completed'
group by c.customer_id, c.customer_name, c.city, c.segment, c.signed_up_on
