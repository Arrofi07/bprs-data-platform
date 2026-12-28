-- One row per account and report. OJK renames and moves lines, so the label and position
-- come from the latest quarter in which the account appears.
with latest as (
    select
        report_code,
        account_key,
        max_by(account_label, (period, bank_code)) as account_label,
        max_by(line_no, (period, bank_code)) as display_order,
        min(period) as first_period,
        max(period) as latest_period
    from {{ ref('stg_report_line') }}
    group by 1, 2
)

select
    report_code,
    account_key,
    account_label,
    display_order,
    cardinality(split(account_key, '::')) as level,
    -- the heading above; it has no row of its own if OJK prints no value beside it
    case
        when strpos(account_key, '::') > 0
            then array_join(slice(split(account_key, '::'), 1, cardinality(split(account_key, '::')) - 1), '::')
    end as parent_account_key,
    first_period,
    latest_period
from latest
