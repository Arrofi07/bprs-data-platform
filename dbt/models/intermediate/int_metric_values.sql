-- Every bank-quarter x metric, including metrics with no matching line, so that the
-- test metric_lines_match can find them.
with reports as (
    select distinct bank_code, period, report_code
    from {{ ref('stg_report_line') }}
)

select
    reports.bank_code,
    reports.period,
    definitions.metric,
    definitions.expected_lines,
    definitions.required,
    count(lines.line_no) as matched_lines,
    sum(lines.value) as value
from reports
inner join {{ ref('metric_definitions') }} as definitions
    on reports.report_code = definitions.report_code
left join {{ ref('stg_report_line') }} as lines
    on reports.bank_code = lines.bank_code
    and reports.period = lines.period
    and reports.report_code = lines.report_code
    and (nullif(definitions.section, '') is null or definitions.section = lines.section)
    and regexp_like(lines.account_label_clean, definitions.label_regex)
group by 1, 2, 3, 4, 5
