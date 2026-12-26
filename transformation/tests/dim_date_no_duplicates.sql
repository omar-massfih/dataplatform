select
    date
from {{ ref('dim_date') }}
group by date
having count(*) > 1
