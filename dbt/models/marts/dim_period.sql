-- Every quarter from the first to the latest loaded one, including quarters without data.
with loaded as (
    select min(period) as first_period, max(period) as latest_period
    from {{ ref('stg_report_line') }}
),

quarters as (
    select last_day_of_month(month_start) as period
    from loaded
    -- step through the first day of the month: 31 March + 3 months is not a quarter end
    cross join unnest(
        sequence(
            date_trunc('month', first_period),
            date_trunc('month', latest_period),
            interval '3' month
        )
    ) as steps (month_start)
)

select
    period,
    cast(year(period) as varchar) || '-Q' || cast(quarter(period) as varchar) as quarter,
    cast(year(period) as integer) as year,
    cast(quarter(period) as integer) as quarter_of_year
from quarters
