-- The five quality classes of every account must add up to its total.
-- Tolerance Rp 5,000: until Sept 2024 amounts were rounded to thousands.
select
    bank_code,
    period,
    account_key,
    sum(case when metric <> 'jumlah' then value else 0 end) as classes,
    sum(case when metric = 'jumlah' then value end) as total
from {{ ref('stg_report_line') }}
where report_code = 'kualitas_aset'
group by 1, 2, 3
having sum(case when metric = 'jumlah' then value end) is null
    or abs(sum(case when metric <> 'jumlah' then value else 0 end)
        - sum(case when metric = 'jumlah' then value end)) > 5000
