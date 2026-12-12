-- config(materialized='view')
select
    cast(payment_id as integer)  as payment_id,
    cast(order_id as integer)    as order_id,
    lower(trim(method))          as method,
    cast(amount_pkr as integer)  as amount_pkr,
    paid_at
from {{ source('raw', 'payments') }}
