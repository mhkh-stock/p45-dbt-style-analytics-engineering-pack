-- config(materialized='view')
-- One row per customer. Raw is append-only, so a re-landed or corrected
-- master row appears again with the same customer_id: staging keeps
-- only the latest landed version, as stg_orders does for orders.
select customer_id, customer_name, city, segment, signed_up_on
from (
    select
        cast(customer_id as integer) as customer_id,
        customer_name,
        city,
        lower(trim(segment))         as segment,
        date(signed_up_on)           as signed_up_on,
        row_number() over (
            partition by cast(customer_id as integer)
            order by _loaded_at desc, rowid desc
        ) as _rn
    from {{ source('raw', 'customers') }}
)
where _rn = 1
