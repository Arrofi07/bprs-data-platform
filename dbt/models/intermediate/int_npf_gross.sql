-- NPF gross from the asset quality report: problem financing (kurang lancar, diragukan,
-- macet) as a share of all financing. Fills older quarters without a published figure,
-- and shows when a published figure is doubtful.
--
-- Empty if the asset quality report leaves out more than 10% of the financing on the
-- balance sheet: 620006 filled in zeros for its murabahah in 2025-Q4, which would give 11%
-- instead of the published 45%. Complete reports cover 93-100%.
with quality as (
    select
        bank_code,
        period,
        sum(case when metric in ('kurang_lancar', 'diragukan', 'macet') then value end) as problem_financing,
        sum(case when metric = 'jumlah' then value end) as all_financing
    from {{ ref('stg_report_line') }}
    where report_code = 'kualitas_aset'
        and account_key in ('piutang', 'pembiayaan bagi hasil', 'pembiayaan sewa', 'ijarah')
    group by 1, 2
)

select
    quality.bank_code,
    quality.period,
    case
        when quality.all_financing >= 0.9 * financing.value
            then round(100 * quality.problem_financing / nullif(financing.value, 0), 2)
    end as npf_gross_hitung
from quality
inner join {{ ref('int_metric_values') }} as financing
    on quality.bank_code = financing.bank_code
    and quality.period = financing.period
    and financing.metric = 'pembiayaan'
