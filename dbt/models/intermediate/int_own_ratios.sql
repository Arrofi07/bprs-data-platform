-- ROA and BOPO calculated from the published profit and loss report.
--
-- Banks do not all use the same formula for the ratios they publish: some count from
-- January, some scale that up to a year, some use the last 12 months. So there are two results:
--   *_hitung        one 12-month formula for every bank, used for the ranking. Empty for the
--                   first three quarters of a bank, which have no 12 months of data.
--   *_min, *_max    the lowest and highest result of all usual formulas. A published ratio
--                   far outside of them is doubtful, see fct_bank_quarter_metrics.
{% set flows = [
    'pendapatan_penyaluran_dana', 'bagi_hasil_nasabah', 'pendapatan_operasional_lain',
    'laba_sebelum_pajak', 'beban_operasional'
] %}

with published as (
    select
        bank_code,
        period,
        max(case when metric = 'total_aset' then value end) as total_aset
        {%- for metric in flows[:4] + ['nonoperasional'] %},
        max(case when metric = '{{ metric }}' then value end) as {{ metric }}
        {%- endfor %}
    from {{ ref('int_metric_values') }}
    group by 1, 2
),

-- Operating costs follow from the profit. The published total of the costs is not used:
-- at 620177 it is up to Rp 10 bn too low since 2025-Q3, while the single cost lines fit the
-- profit. own_costs_match_the_cost_lines.sql compares the two.
amounts as (
    select
        *,
        pendapatan_penyaluran_dana - bagi_hasil_nasabah + pendapatan_operasional_lain
            + nonoperasional - laba_sebelum_pajak as beban_operasional
    from published
),

-- Amounts are counted from January. Last 12 months = this year so far + all of last year
-- - last year up to the same quarter.
twelve_months as (
    select
        this_year.*,
        (
            this_year.total_aset + one_back.total_aset + two_back.total_aset + three_back.total_aset
        ) / 4 as average_aset
        {%- for flow in flows %},
        case
            when month(this_year.period) = 12 then this_year.{{ flow }}
            else this_year.{{ flow }} + last_december.{{ flow }} - year_before.{{ flow }}
        end as {{ flow }}_12
        {%- endfor %}
    from amounts as this_year
    {%- for name, months in [('one_back', 3), ('two_back', 6), ('three_back', 9), ('year_before', 12)] %}
    left join amounts as {{ name }}
        on this_year.bank_code = {{ name }}.bank_code
        and {{ name }}.period = last_day_of_month(date_add('month', -{{ months }}, this_year.period))
    {%- endfor %}
    left join amounts as last_december
        on this_year.bank_code = last_december.bank_code
        and last_december.period = date_add('day', -1, date_trunc('year', this_year.period))
),

formulas as (
    select
        bank_code,
        period,
        beban_operasional,
        100 * laba_sebelum_pajak / nullif(total_aset, 0) as roa_since_january,
        100 * laba_sebelum_pajak * 12 / month(period) / nullif(total_aset, 0) as roa_scaled_to_a_year,
        100 * laba_sebelum_pajak_12 / nullif(average_aset, 0) as roa_12_months
        {%- for suffix in ['', '_12'] %},
        -- the customers' share of the profit counted as a cost
        100 * (beban_operasional{{ suffix }} + bagi_hasil_nasabah{{ suffix }})
            / nullif(pendapatan_penyaluran_dana{{ suffix }} + pendapatan_operasional_lain{{ suffix }}, 0)
            as bopo_gross{{ suffix }},
        -- the customers' share of the profit deducted from the income
        100 * beban_operasional{{ suffix }}
            / nullif(
                pendapatan_penyaluran_dana{{ suffix }} - bagi_hasil_nasabah{{ suffix }}
                + pendapatan_operasional_lain{{ suffix }}, 0
            ) as bopo_net{{ suffix }}
        {%- endfor %}
    from twelve_months
)

-- least and greatest are empty as soon as one value is, so missing formulas are replaced
select
    bank_code,
    period,
    round(roa_12_months, 2) as roa_hitung,
    round(bopo_gross_12, 2) as bopo_hitung,
    beban_operasional,
    {%- for bound, function in [('min', 'least'), ('max', 'greatest')] %}
    {{ function }}(
        roa_since_january, roa_scaled_to_a_year, coalesce(roa_12_months, roa_since_january)
    ) as roa_{{ bound }},
    {{ function }}(
        bopo_gross,
        coalesce(bopo_net, bopo_gross),
        coalesce(bopo_gross_12, bopo_gross),
        coalesce(bopo_net_12, bopo_gross)
    ) as bopo_{{ bound }}{{ ',' if not loop.last }}
    {%- endfor %}
from formulas
