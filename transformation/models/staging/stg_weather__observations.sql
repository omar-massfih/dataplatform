-- Pass-through for now. The shape to expect: `max_table_nesting: 0` on the
-- landing resource keeps Frost's `observations` array inline as one JSON
-- column instead of shredding it into a child table, so unnesting it with
-- jsonb_array_elements is this model's eventual job.
select *
from {{ source('bronze', 'weather_observations') }}
