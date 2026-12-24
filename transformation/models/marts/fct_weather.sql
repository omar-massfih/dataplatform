with staged as (
    select
        source_id,
        reference_time,
        observations
    from {{ ref('stg_weather__weather_observations') }}
),
elements as (
    select
        staged.source_id,
        staged.reference_time,
        observation.value as observation
    from staged
    cross join lateral jsonb_array_elements(staged.observations::jsonb) as observation(value)
),
measurements as (
    select
        source_id,
        reference_time,
        max(
            case
                when observation ->> 'elementId' = 'air_temperature'
                then (observation ->> 'value')::double precision
            end
        ) as air_temperature,
        max(
            case
                when observation ->> 'elementId' = 'sum(precipitation_amount PT1H)'
                then (observation ->> 'value')::double precision
            end
        ) as precipitation_amount,
        max(
            case
                when observation ->> 'elementId' = 'wind_speed'
                then (observation ->> 'value')::double precision
            end
        ) as wind_speed
    from elements
    group by source_id, reference_time
)
select
    measurements.source_id,
    measurements.reference_time,
    dim_date.date,
    measurements.air_temperature,
    measurements.precipitation_amount,
    measurements.wind_speed
from measurements
inner join {{ ref('dim_date') }} as dim_date
    on dim_date.date = measurements.reference_time::date
