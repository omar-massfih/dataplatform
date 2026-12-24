select
    date,
    local_name,
    valid_from,
    valid_to
from {{ source('holidays_transform', 'public_holidays') }}
where valid_to is null
