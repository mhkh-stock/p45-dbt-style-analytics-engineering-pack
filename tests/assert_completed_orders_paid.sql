-- severity: warn
-- Singular test: every completed order should have a payment.
select order_id, order_date, net_pkr
from {{ ref('fct_orders') }}
where status = 'completed' and paid_pkr = 0
