-- One row per city per day, ready for the dashboard.

with hourly as (

    select * from {{ ref('fct_air_quality_hourly') }}

),

daily as (

    select
        city_id,
        reading_date,
        avg(pm2_5) as avg_pm2_5,
        avg(pm10) as avg_pm10,
        avg(nitrogen_dioxide) as avg_nitrogen_dioxide,
        max(pm2_5) as max_pm2_5,
        count(pm2_5 + pm10 + nitrogen_dioxide)::integer as hours_measured
    from hourly
    group by city_id, reading_date

)

select
    daily.city_id || '|' || strftime(daily.reading_date, '%Y-%m-%d') as city_day_id,
    daily.city_id,
    dim_city.city_name,
    daily.reading_date,
    daily.avg_pm2_5,
    daily.avg_pm10,
    daily.avg_nitrogen_dioxide,
    daily.max_pm2_5,
    daily.hours_measured,
    -- India's CPCB bands for 24-hour average PM2.5.
    case
        when daily.avg_pm2_5 is null then 'No data'
        when daily.avg_pm2_5 <= 30 then 'Good'
        when daily.avg_pm2_5 <= 60 then 'Satisfactory'
        when daily.avg_pm2_5 <= 90 then 'Moderate'
        when daily.avg_pm2_5 <= 120 then 'Poor'
        when daily.avg_pm2_5 <= 250 then 'Very poor'
        else 'Severe'
    end as pm2_5_band
from daily
inner join {{ ref('dim_city') }} as dim_city on daily.city_id = dim_city.city_id
