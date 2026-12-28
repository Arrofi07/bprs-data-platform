-- OJK publishes net profit counted from January. This gives the profit of each quarter
-- alone: Q1 as published, later quarters minus the quarter before. Empty if the quarter
-- before is not loaded.
with published as (
    select
        bank_code,
        period,
        value,
        lag(value) over (partition by bank_code order by period) as previous_value,
        lag(period) over (partition by bank_code order by period) as previous_period
    from {{ ref('int_metric_values') }}
    where metric = 'laba_bersih'
)

select
    bank_code,
    period,
    case
        when quarter(period) = 1 then value
        when previous_period = last_day_of_month(date_add('month', -3, period))
            then value - previous_value
    end as laba_bersih_kuartal
from published
