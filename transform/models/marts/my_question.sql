-- YOUR TURN: this query works. Change the label line to ask something new.
-- Keep the column names: the dashboard draws one bar per city for each label.

select
    city_name,
    'Last 90 days' as label,
    round(avg(avg_pm2_5), 1) as value,
    count(*) as days
from {{ ref('fct_air_quality_daily') }}
group by city_name, label
order by city_name, label
