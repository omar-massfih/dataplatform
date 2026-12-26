select
    station_id
from {{ ref('stg_stations__stations') }}
group by station_id
having count(*) > 1
