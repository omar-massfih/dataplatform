select hour_utc
from {{ ref('fct_bysykkel_weather_hourly') }}
group by hour_utc
having count(*) > 1 or hour_utc is null
