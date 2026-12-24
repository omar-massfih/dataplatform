select
    source_id,
    reference_time,
    valid_from,
    valid_to
from {{ source('weather_transform', 'weather_observations') }}
where valid_to is null
