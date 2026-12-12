-- P45 analysis queries against the built database
-- (data/processed/analytics.db). Revenue = completed orders only.

-- 1. Headline tie-out: fact vs daily mart must match to the rupee
SELECT (SELECT sum(net_pkr) FROM fct_orders WHERE status = 'completed')
           AS fct_net_pkr,
       (SELECT sum(net_revenue_pkr) FROM fct_daily_revenue)
           AS daily_net_pkr;

-- 2. Status mix in the fact
SELECT status, count(*) AS orders, sum(net_pkr) AS net_pkr
FROM fct_orders GROUP BY status ORDER BY orders DESC;

-- 3. Channel mix (the 2 'whatsapp' rows are the planted test failure)
SELECT channel, count(*) AS completed_orders, sum(net_pkr) AS net_pkr
FROM fct_orders WHERE status = 'completed'
GROUP BY channel ORDER BY completed_orders DESC;

-- 4. Category gross sold on completed orders
SELECT category, sum(units_sold) AS units, sum(gross_sold_pkr) AS gross_pkr
FROM dim_products GROUP BY category ORDER BY gross_pkr DESC;

-- 5. Top 10 customers by lifetime net revenue
SELECT customer_id, city, segment, completed_orders, lifetime_net_pkr
FROM dim_customers ORDER BY lifetime_net_pkr DESC LIMIT 10;

-- 6. Best and worst revenue days
SELECT order_date, completed_orders, net_revenue_pkr
FROM fct_daily_revenue ORDER BY net_revenue_pkr DESC LIMIT 5;

-- 7. Completed orders with no payment (singular test, as a query)
SELECT order_id, order_date, net_pkr FROM fct_orders
WHERE status = 'completed' AND paid_pkr = 0;

-- 8. Discounts above the 30% policy cap (singular test, as a query)
SELECT order_id, discount_pct, gross_pkr, discount_pkr FROM fct_orders
WHERE discount_pct > 30 ORDER BY discount_pct DESC;

-- 9. Source freshness at the reference time
SELECT 'raw.orders' AS source, max(_loaded_at) AS newest FROM raw_orders
UNION ALL SELECT 'raw.order_items', max(_loaded_at) FROM raw_order_items
UNION ALL SELECT 'raw.payments', max(_loaded_at) FROM raw_payments
UNION ALL SELECT 'raw.customers', max(_loaded_at) FROM raw_customers
UNION ALL SELECT 'raw.products', max(_loaded_at) FROM raw_products;

-- 10. Margin by month
SELECT substr(order_date, 1, 7) AS month, count(*) AS completed_orders,
       sum(net_pkr) AS net_pkr, sum(margin_pkr) AS margin_pkr
FROM fct_orders WHERE status = 'completed' GROUP BY month ORDER BY month;
