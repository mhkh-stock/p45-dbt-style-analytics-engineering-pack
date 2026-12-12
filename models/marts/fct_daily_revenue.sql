-- config(materialized='table')
-- Daily revenue mart: completed orders only, one row per day.
select
    order_date,
    count(*)        as completed_orders,
    sum(units)      as units,
    sum(gross_pkr)  as gross_pkr,
    sum(discount_pkr) as discount_pkr,
    sum(net_pkr)    as net_revenue_pkr,
    sum(margin_pkr) as margin_pkr
from {{ ref('fct_orders') }}
where status = 'completed'
group by order_date
