select
    station_id,
    name,
    address,
    capacity,
    cross_street,
    is_virtual_station,
    lat,
    lon,
    valid_from,
    valid_to
from {{ source('stations_transform', 'stations') }}
where valid_to is null
