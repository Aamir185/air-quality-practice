-- Use this when the unique check fails. It lists the files that hold the same readings.

with repeated as (

    select reading_id
    from {{ ref('fct_air_quality_hourly') }}
    group by reading_id
    having count(*) > 1

)

select
    city_id,
    parse_filename(source_file) as file_name,
    count(*) as repeated_rows
from {{ ref('fct_air_quality_hourly') }}
where reading_id in (select reading_id from repeated)
group by city_id, file_name
order by city_id, file_name
