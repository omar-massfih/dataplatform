select
    staged.station_id,
    staged.name,
    staged.address,
    staged.capacity,
    staged.cross_street,
    staged.is_virtual_station,
    staged.lat,
    staged.lon
from {{ ref('stg_stations__stations') }} as staged
