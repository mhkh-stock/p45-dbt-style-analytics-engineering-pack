-- severity: warn
-- Singular test: every completed order should be paid in full.
-- paid <> net catches unpaid, part-paid and overpaid orders alike;
-- checking paid = 0 alone would let a half payment pass silently.
select order_id, order_date, net_pkr, paid_pkr
from {{ ref('fct_orders') }}
where status = 'completed' and paid_pkr <> net_pkr
