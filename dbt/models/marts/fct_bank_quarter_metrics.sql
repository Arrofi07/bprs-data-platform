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
    current_quarter.bank_code,
    banks.bank_name,
    current_quarter.period,
    cast(year(current_quarter.period) as varchar) || '-Q' || cast(quarter(current_quarter.period) as varchar) as quarter
    {%- for metric in amounts %},
    current_quarter.{{ metric }} as {{ metric }}_rupiah
    {%- endfor %},
    profit.laba_bersih_kuartal as laba_bersih_kuartal_rupiah
    {%- for metric in growth %},
    case
        when current_quarter.has_previous_quarter
            then round(100 * (current_quarter.{{ metric }} / nullif(current_quarter.previous_{{ metric }}, 0) - 1), 2)
    end as {{ metric }}_qoq_persen,
    round(100 * (current_quarter.{{ metric }} / nullif(year_before.{{ metric }}, 0) - 1), 2)
        as {{ metric }}_yoy_persen
    {%- endfor %}
    {%- for metric in ratios %},
    current_quarter.{{ metric }} as {{ metric }}_persen
    {%- endfor %},
    npf.npf_gross_hitung as npf_gross_hitung_persen,
    -- Published NPF gross is more than 1 percentage point away from our own calculation, or
    -- the figures are impossible: net above gross, or a share outside 0-100%. Every part is
    -- coalesced, because older quarters have no published NPF gross.
    coalesce(abs(current_quarter.npf_gross - npf.npf_gross_hitung) > 1, false)
        or coalesce(current_quarter.npf_net > current_quarter.npf_gross, false)
        or coalesce(current_quarter.npf_net not between 0 and 100, false)
        or coalesce(current_quarter.npf_gross not between 0 and 100, false) as rasio_meragukan
from with_previous as current_quarter
inner join banks
    on current_quarter.bank_code = banks.bank_code
    and current_quarter.period = banks.period
left join metrics as year_before
    on current_quarter.bank_code = year_before.bank_code
    and year_before.period = last_day_of_month(date_add('month', -12, current_quarter.period))
left join {{ ref('int_quarterly_profit') }} as profit
    on current_quarter.bank_code = profit.bank_code
    and current_quarter.period = profit.period
left join {{ ref('int_npf_gross') }} as npf
    on current_quarter.bank_code = npf.bank_code
    and current_quarter.period = npf.period
