-- config(materialized='view')
select
    cast(customer_id as integer) as customer_id,
    customer_name,
    city,
    lower(trim(segment))         as segment,
    date(signed_up_on)           as signed_up_on
from {{ source('raw', 'customers') }}
