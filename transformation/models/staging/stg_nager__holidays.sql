-- Pass-through for now. `types` arrives as a JSON column holding e.g.
-- ["Public"], for the same max_table_nesting reason as weather.
select *
from {{ source('bronze', 'public_holidays') }}
