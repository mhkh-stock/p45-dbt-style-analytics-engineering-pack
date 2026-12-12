-- severity: error
-- Singular test: no completed order may have negative net revenue.
select order_id, net_pkr
from {{ ref('fct_orders') }}
where status = 'completed' and net_pkr < 0
