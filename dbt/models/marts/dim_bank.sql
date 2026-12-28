-- One row per bank, with the name from its latest report.
select
    bank_code,
    max_by(bank_name_in_report, period) as bank_name,
    min(period) as first_period,
    max(period) as latest_period,
    count(distinct period) as quarters_loaded
from {{ ref('stg_report_line') }}
group by 1
