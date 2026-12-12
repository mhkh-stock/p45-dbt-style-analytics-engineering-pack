-- severity: error
-- Singular test: quantities, prices, discounts and payments must be
-- in a sane range. A negative qty or discount silently moves revenue
-- while every unique/not_null test still passes, so range rules live
-- here as one named test.
select 'order_line' as kind, item_id as id, qty as value
from {{ ref('stg_order_items') }}
where qty <= 0 or unit_price_pkr < 0
union all
select 'discount_pct', order_id, discount_pct
from {{ ref('fct_orders') }}
where discount_pct < 0 or discount_pct > 100
union all
select 'order_without_lines', order_id, line_count
from {{ ref('fct_orders') }}
where status = 'completed' and line_count = 0
union all
select 'payment', payment_id, amount_pkr
from {{ ref('stg_payments') }}
where amount_pkr <= 0
