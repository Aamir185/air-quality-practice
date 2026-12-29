-- Returns a row for each city that has no readings on the newest day.
-- Empty rows count as missing, so a source that answers with blanks stops the run.
-- Gaps on older days only raise a warning: see hours_measured in _marts.yml.

with latest as (

    select
        dim_city.city_id,
        max(daily.reading_date) filter (where daily.hours_measured > 0) as latest_date
    from {{ ref('dim_city') }} as dim_city
    left join {{ ref('fct_air_quality_daily') }} as daily on dim_city.city_id = daily.city_id
    group by dim_city.city_id

)

select *
from latest
where
    latest_date is null
    or latest_date < (select max(reading_date) from {{ ref('fct_air_quality_daily') }})
