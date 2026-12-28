-- NPF gross from the asset quality report: problem financing (kurang lancar, diragukan,
-- macet) as a share of all financing. Fills older quarters without a published figure,
-- and shows when a published figure is doubtful.
with problem_financing as (
    select bank_code, period, sum(value) as value
    from {{ ref('stg_report_line') }}
    where report_code = 'kualitas_aset'
        and metric in ('kurang_lancar', 'diragukan', 'macet')
        and account_key in ('piutang', 'pembiayaan bagi hasil', 'pembiayaan sewa', 'ijarah')
    group by 1, 2
)

select
    problem_financing.bank_code,
    problem_financing.period,
    round(100 * problem_financing.value / nullif(financing.value, 0), 2) as npf_gross_hitung
from problem_financing
inner join {{ ref('int_metric_values') }} as financing
    on problem_financing.bank_code = financing.bank_code
    and problem_financing.period = financing.period
    and financing.metric = 'pembiayaan'
