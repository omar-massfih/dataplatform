select
    date,
    local_name
from {{ ref('stg_holidays__public_holidays') }}
group by date, local_name
having count(*) > 1
