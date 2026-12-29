{% set amounts = ['total_aset', 'dana_pihak_ketiga', 'pembiayaan', 'laba_bersih'] %}
{% set ratios = ['kpmm', 'npf_net', 'npf_gross', 'roa', 'bopo', 'fdr', 'cash_ratio'] %}
{% set growth = ['total_aset', 'dana_pihak_ketiga', 'pembiayaan'] %}
-- our own ratio, and whether a high value is good
{% set ranked = {'npf_gross_hitung': 'asc', 'roa_hitung': 'desc', 'bopo_hitung': 'asc'} %}
{% set fewest_banks_for_a_rank = 5 %}

with banks as (
    select bank_code, period, max(bank_name_in_report) as bank_name
    from {{ ref('stg_report_line') }}
    group by 1, 2
),

metrics as (
    select
        bank_code,
        period
        {%- for metric in amounts + ratios + ['modal'] %},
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
),

combined as (
    select
        current_quarter.bank_code,
        banks.bank_name,
        dim_bank.size_group,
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
        own.roa_hitung as roa_hitung_persen,
        own.bopo_hitung as bopo_hitung_persen,

        -- Doubtful ratios: the published value cannot be right, or is far from what the bank's
        -- other reports give. Every part is coalesced, because older quarters have gaps.
        coalesce(abs(current_quarter.npf_gross - npf.npf_gross_hitung) > 1, false)
            or coalesce(current_quarter.npf_net > current_quarter.npf_gross, false)
            or coalesce(current_quarter.npf_net not between 0 and 100, false)
            or coalesce(current_quarter.npf_gross not between 0 and 100, false) as npf_meragukan,
        -- a loss with a positive ROA is not a mistake by itself: the last 12 months can be positive
        coalesce(current_quarter.roa not between own.roa_min - 2 and own.roa_max + 2, false)
            or coalesce(
                current_quarter.roa = 0 and 0 not between own.roa_min - 0.5 and own.roa_max + 0.5, false
            ) as roa_meragukan,
        coalesce(current_quarter.bopo not between own.bopo_min - 20 and own.bopo_max + 20, false)
            or coalesce(current_quarter.bopo <= 0, false) as bopo_meragukan,
        coalesce(current_quarter.kpmm = 0 and current_quarter.modal > 0, false) as kpmm_meragukan,
        coalesce(current_quarter.fdr < 5 and current_quarter.pembiayaan > 0, false) as fdr_meragukan
    from with_previous as current_quarter
    inner join banks
        on current_quarter.bank_code = banks.bank_code
        and current_quarter.period = banks.period
    inner join {{ ref('dim_bank') }} as dim_bank
        on current_quarter.bank_code = dim_bank.bank_code
    left join metrics as year_before
        on current_quarter.bank_code = year_before.bank_code
        and year_before.period = last_day_of_month(date_add('month', -12, current_quarter.period))
    left join {{ ref('int_quarterly_profit') }} as profit
        on current_quarter.bank_code = profit.bank_code
        and current_quarter.period = profit.period
    left join {{ ref('int_npf_gross') }} as npf
        on current_quarter.bank_code = npf.bank_code
        and current_quarter.period = npf.period
    left join {{ ref('int_own_ratios') }} as own
        on current_quarter.bank_code = own.bank_code
        and current_quarter.period = own.period
)

-- Ranks compare banks of the same size group in the same quarter, by our own calculation,
-- because the published ratios follow different formulas. A mistake in a published ratio
-- therefore does not change a rank.
select
    *,
    npf_meragukan or roa_meragukan or bopo_meragukan or kpmm_meragukan or fdr_meragukan
        as rasio_meragukan
    {%- for ratio, direction in ranked.items() %}
    {%- set name = ratio | replace('_hitung', '') %},
    case
        when {{ ratio }}_persen is not null
            and count({{ ratio }}_persen) over (partition by size_group, period) >= {{ fewest_banks_for_a_rank }}
            then rank() over (partition by size_group, period order by {{ ratio }}_persen {{ direction }} nulls last)
    end as {{ name }}_peringkat,
    count({{ ratio }}_persen) over (partition by size_group, period) as {{ name }}_jumlah_bank
    {%- endfor %}
from combined
