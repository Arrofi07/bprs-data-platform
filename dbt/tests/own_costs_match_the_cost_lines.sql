-- Operating costs derived from the profit must equal the sum of the single cost lines.
-- Tolerance Rp 10,000: until Sept 2024 amounts were rounded to thousands.
with cost_lines as (
    select bank_code, period, sum(value) as total
    from {{ ref('stg_report_line') }}
    where report_code = 'laba_rugi'
        and account_key like 'beban operasional::%'
    group by 1, 2
)

select own.bank_code, own.period, own.beban_operasional, cost_lines.total
from {{ ref('int_own_ratios') }} as own
left join cost_lines
    on own.bank_code = cost_lines.bank_code
    and own.period = cost_lines.period
where cost_lines.total is null
    or own.beban_operasional is null
    or abs(own.beban_operasional - cost_lines.total) > 10000
