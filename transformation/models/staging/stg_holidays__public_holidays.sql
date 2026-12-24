select *
from {{ source('holidays_transform', 'public_holidays') }}
where valid_to is null
