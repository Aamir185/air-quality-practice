-- One row per city per hour: the most detailed table, and the one to explore.
-- Rebuilt in full on every run, which takes about a second at this size.

select
    city_id || '|' || strftime(observed_at, '%Y-%m-%d %H:%M') as reading_id,
    city_id,
    observed_at,
    observed_at::date as reading_date,
    hour(observed_at)::integer as reading_hour,
    pm2_5,
    pm10,
    nitrogen_dioxide,
    source_file
from {{ ref('stg_air_quality') }}
