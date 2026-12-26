select
    station_id
from {{ ref('dim_station') }}
group by station_id
having count(*) > 1
