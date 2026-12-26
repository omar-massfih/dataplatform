select hour_utc
from {{ ref('fct_bysykkel_weather_hourly') }}
where local_date is distinct from (hour_utc at time zone 'Europe/Oslo')::date
   or local_hour is distinct from extract(hour from hour_utc at time zone 'Europe/Oslo')::int
   or (trips = 0 and local_hour between 1 and 4)
   or ((precipitation_mm is null) <> (wetness is null))
   or ((temperature_c is null) <> (temperature_band is null))
