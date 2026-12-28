{% set amounts = ['total_aset', 'dana_pihak_ketiga', 'pembiayaan', 'laba_bersih'] %}
{% set ratios = ['kpmm', 'npf_net', 'npf_gross', 'roa', 'bopo', 'fdr', 'cash_ratio'] %}
{% set growth = ['total_aset', 'dana_pihak_ketiga', 'pembiayaan'] %}

with banks as (
    select bank_code, period, max(bank_name_in_report) as bank_name
    from {{ ref('stg_report_line') }}
    group by 1, 2
),

metrics as (
    select
        bank_code,
        period
        {%- for metric in amounts + ratios %},
        max(case when metric = '{{ metric }}' then value end) as {{ metric }}
        {%- endfor %}
    from {{ ref('int_metric_values') }}
    group by 1, 2
),

with_previous as (
    select
        *,
        -- true if the row before is really the quarter before, not an older one
        coalesce(
            lag(period) over (partition by bank_code order by period)
            = last_day_of_month(date_add('month', -3, period)),
            false
        ) as has_previous_quarter
        {%- for metric in growth %},
        lag({{ metric }}) over (partition by bank_code order by period) as previous_{{ metric }}
        {%- endfor %}
    from metrics
)

select
    metrics.bank_code,
    banks.bank_name,
    metrics.period,
    cast(year(metrics.period) as varchar) || '-Q' || cast(quarter(metrics.period) as varchar) as quarter
    {%- for metric in amounts %},
    metrics.{{ metric }} as {{ metric }}_rupiah
    {%- endfor %},
    profit.laba_bersih_kuartal as laba_bersih_kuartal_rupiah
    {%- for metric in growth %},
    case
        when metrics.has_previous_quarter
            then round(100 * (metrics.{{ metric }} / nullif(metrics.previous_{{ metric }}, 0) - 1), 2)
    end as {{ metric }}_qoq_persen
    {%- endfor %}
    {%- for metric in ratios %},
    metrics.{{ metric }} as {{ metric }}_persen
    {%- endfor %},
    npf.npf_gross_hitung as npf_gross_hitung_persen,
    -- published NPF gross is more than 1 percentage point away from our own calculation
    coalesce(abs(metrics.npf_gross - npf.npf_gross_hitung) > 1, false) as rasio_meragukan
from with_previous as metrics
inner join banks
    on metrics.bank_code = banks.bank_code
    and metrics.period = banks.period
left join {{ ref('int_quarterly_profit') }} as profit
    on metrics.bank_code = profit.bank_code
    and metrics.period = profit.period
left join {{ ref('int_npf_gross') }} as npf
    on metrics.bank_code = npf.bank_code
    and metrics.period = npf.period
