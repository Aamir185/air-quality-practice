-- One row per city per hour of the day, averaged over the last 90 days.
-- It answers: when is the air usually best, and when is it worst?

with hourly as (

    select * from {{ ref('fct_air_quality_hourly') }}

),

recent as (

    select * from hourly
    where reading_date > (select max(reading_date) from hourly) - 90

)

select
    recent.city_id || '|' || recent.reading_hour as city_hour_id,
    recent.city_id,
    dim_city.city_name,
    recent.reading_hour,
    avg(recent.pm2_5) as avg_pm2_5,
    avg(recent.pm10) as avg_pm10,
    avg(recent.nitrogen_dioxide) as avg_nitrogen_dioxide
from recent
inner join {{ ref('dim_city') }} as dim_city on recent.city_id = dim_city.city_id
group by recent.city_id, dim_city.city_name, recent.reading_hour
