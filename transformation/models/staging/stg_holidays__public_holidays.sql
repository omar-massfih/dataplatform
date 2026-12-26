select distinct on (date, local_name)
    date,
    local_name,
    valid_from,
    valid_to
from {{ source('holidays_transform', 'public_holidays') }}
where valid_to is null
order by date, local_name, valid_from desc nulls last
