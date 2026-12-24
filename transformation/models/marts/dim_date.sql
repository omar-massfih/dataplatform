with holidays as (
    select
        staged.date::date as holiday_date,
        staged.local_name
    from {{ ref('stg_holidays__public_holidays') }} as staged
),
bounds as (
    select
        make_date(extract(year from min(holiday_date))::int, 1, 1) as start_date,
        make_date(extract(year from max(holiday_date))::int, 12, 31) as end_date
    from holidays
),
spine as (
    select generate_series(start_date, end_date, interval '1 day')::date as calendar_date
    from bounds
),
holiday_days as (
    select
        holiday_date,
        count(*) as holiday_count,
        string_agg(local_name, ', ' order by local_name) as holiday_name
    from holidays
    group by holiday_date
)
select
    spine.calendar_date as date,
    extract(year from spine.calendar_date)::int as year,
    extract(quarter from spine.calendar_date)::int as quarter,
    extract(month from spine.calendar_date)::int as month,
    trim(to_char(spine.calendar_date, 'Month')) as month_name,
    extract(day from spine.calendar_date)::int as day,
    extract(isodow from spine.calendar_date)::int as day_of_week,
    trim(to_char(spine.calendar_date, 'Day')) as day_name,
    extract(isodow from spine.calendar_date) in (6, 7) as is_weekend,
    holiday_days.holiday_date is not null as is_holiday,
    coalesce(holiday_days.holiday_count, 0) as holiday_count,
    holiday_days.holiday_name
from spine
left join holiday_days on holiday_days.holiday_date = spine.calendar_date
