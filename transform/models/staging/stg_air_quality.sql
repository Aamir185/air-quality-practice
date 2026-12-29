-- Pick the columns, and keep only the cities we track. No business logic here.
-- Duplicates are not hidden: ingest.py cannot create them, so if one appears
-- something is wrong, and the unique test on the hourly table should stop the run.

with source as (

    select * from {{ source('raw', 'air_quality') }}

),

tracked_cities as (

    select city_id from {{ ref('cities') }}

)

select
    source.city_id,
    source.observed_at,
    source.pm2_5,
    source.pm10,
    source.nitrogen_dioxide,
    source.ingested_at,
    source.source_file
from source
-- Cities removed from cities.csv keep their raw files, but leave the reports.
inner join tracked_cities on source.city_id = tracked_cities.city_id
