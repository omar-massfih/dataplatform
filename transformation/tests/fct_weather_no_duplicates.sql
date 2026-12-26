select
    source_id,
    reference_time
from {{ ref('fct_weather') }}
group by source_id, reference_time
having count(*) > 1
