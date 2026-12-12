-- severity: warn
-- Singular test: discount must stay within the 30% policy cap.
select order_id, discount_pct, gross_pkr
from {{ ref('fct_orders') }}
where discount_pct > 30
