-- One row per version of a station: bronze loads this resource scd2, so a
-- rename or a move closes the old row rather than overwriting it.
--
-- Deliberately does NOT filter to current. Filtering here would discard in
-- staging exactly what the scd2 disposition exists to keep, and a
-- point-in-time join needs every version. Consumers that want today's list
-- filter on is_current.
select
    *,
    _dlt_valid_to is null as is_current
from {{ source('bronze', 'stations') }}
