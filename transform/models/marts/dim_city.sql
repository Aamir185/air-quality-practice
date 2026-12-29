-- One row per city: the "who" of the model.

select
    city_id,
    city_name,
    latitude,
    longitude
from {{ ref('cities') }}
