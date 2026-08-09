-- Pass-through until the column names are checked against a loaded database
-- rather than guessed from the CSV header. Renames and casts belong here.
select *
from {{ source('bronze', 'trips') }}
