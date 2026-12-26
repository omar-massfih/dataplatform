select
    started_at,
    start_station_id,
    end_station_id
from {{ ref('stg_trips__trips') }}
group by started_at, start_station_id, end_station_id
having count(*) > 1
