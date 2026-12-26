select
    staged.started_at,
    staged.ended_at,
    dim_date.date,
    start_station.station_id as start_station_id,
    end_station.station_id as end_station_id,
    staged.duration
from {{ ref('stg_trips__trips') }} as staged
inner join {{ ref('dim_date') }} as dim_date
    on dim_date.date = staged.started_at::date
inner join {{ ref('dim_station') }} as start_station
    on start_station.station_id = staged.start_station_id::varchar
inner join {{ ref('dim_station') }} as end_station
    on end_station.station_id = staged.end_station_id::varchar
