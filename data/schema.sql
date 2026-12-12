-- Raw source tables as landed (SAMPLE). Raw is append-only: batch 2
-- rows are INSERTed, never UPDATEd, so a late correction appears as a
-- second row for the same order_id and staging dedupes it.
-- Model DDL is not here: models are the .sql files under models/,
-- materialized by src/engine.py (view / table / incremental).

CREATE TABLE raw_orders (
    order_id     INTEGER,
    customer_id  INTEGER,
    order_date   TEXT,
    status       TEXT,
    channel      TEXT,
    discount_pct REAL,
    updated_at   TEXT,   -- incremental watermark
    _loaded_at   TEXT    -- freshness field
);
CREATE TABLE raw_order_items (
    item_id INTEGER, order_id INTEGER, product_id INTEGER,
    qty INTEGER, unit_price_pkr INTEGER, _loaded_at TEXT
);
CREATE TABLE raw_payments (
    payment_id INTEGER, order_id INTEGER, method TEXT,
    amount_pkr INTEGER, paid_at TEXT, _loaded_at TEXT
);
CREATE TABLE raw_customers (
    customer_id INTEGER, customer_name TEXT, city TEXT, segment TEXT,
    signed_up_on TEXT, _loaded_at TEXT
);
CREATE TABLE raw_products (
    product_id INTEGER, product_name TEXT, category TEXT,
    unit_cost_pkr INTEGER, list_price_pkr INTEGER, _loaded_at TEXT
);
