select
    source_id,
    reference_time
from {{ ref('stg_weather__weather_observations') }}
group by source_id, reference_time
having count(*) > 1
