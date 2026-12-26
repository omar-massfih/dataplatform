with trip_hours as (
    select
        date_trunc('hour', started_at::timestamptz, 'UTC') as hour_utc,
        count(*) as trips
    from {{ ref('stg_trips__trips') }}
    group by 1
),
trip_watermark as (
    select max(hour_utc) as last_trip_hour
    from trip_hours
),
trip_days as (
    select distinct (hour_utc at time zone 'Europe/Oslo')::date as local_date
    from trip_hours
),
operating_hours as (
    select
        trip_days.local_date,
        hours.hour_utc,
        extract(hour from hours.hour_utc at time zone 'Europe/Oslo')::int as local_hour
    from trip_days
    cross join lateral generate_series(
        trip_days.local_date::timestamp at time zone 'Europe/Oslo',
        (trip_days.local_date + 1)::timestamp at time zone 'Europe/Oslo' - interval '1 hour',
        interval '1 hour'
    ) as hours(hour_utc)
),
observations as (
    select
        observation.value ->> 'elementId' as element_id,
        (observation.value ->> 'value')::numeric as measurement,
        staged.reference_time::timestamptz as observed_at
    from {{ ref('stg_weather__weather_observations') }} as staged
    cross join lateral jsonb_array_elements(staged.observations::jsonb) as observation(value)
    where staged.source_id in ('SN18700', 'SN18700:0')
      and observation.value ->> 'timeResolution' = 'PT1H'
      and observation.value ->> 'elementId' in ('air_temperature', 'sum(precipitation_amount PT1H)')
),
weather_hours as (
    select
        case
            when element_id = 'air_temperature' then date_trunc('hour', observed_at, 'UTC')
            else date_trunc('hour', observed_at - interval '1 hour', 'UTC')
        end as hour_utc,
        avg(measurement) filter (where element_id = 'air_temperature') as temperature_c,
        avg(measurement) filter (
            where element_id = 'sum(precipitation_amount PT1H)' and measurement >= 0
        ) as precipitation_mm
    from observations
    group by 1
),
holidays as (
    select distinct date::date as local_date
    from {{ ref('stg_holidays__public_holidays') }}
),
report_hours as (
    select hour_utc, local_date, local_hour
    from operating_hours
    cross join trip_watermark
    where (local_hour >= 5 or local_hour = 0)
      and hour_utc <= last_trip_hour
    union
    select
        hour_utc,
        (hour_utc at time zone 'Europe/Oslo')::date,
        extract(hour from hour_utc at time zone 'Europe/Oslo')::int
    from trip_hours
)
select
    report_hours.hour_utc,
    report_hours.local_date,
    report_hours.local_hour,
    extract(isodow from report_hours.local_date) in (6, 7) as is_weekend,
    holidays.local_date is not null as is_holiday,
    coalesce(trip_hours.trips, 0) as trips,
    weather_hours.temperature_c,
    (floor(weather_hours.temperature_c / 5) * 5)::int as temperature_band,
    weather_hours.precipitation_mm,
    case
        when weather_hours.precipitation_mm > 0 then 'Wet'
        when weather_hours.precipitation_mm = 0 then 'Dry'
    end as wetness
from report_hours
left join trip_hours using (hour_utc)
left join weather_hours using (hour_utc)
left join holidays using (local_date)
