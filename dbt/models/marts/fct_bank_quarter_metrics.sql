{% set amounts = ['total_aset', 'dana_pihak_ketiga', 'pembiayaan', 'laba_bersih'] %}
{% set ratios = ['kpmm', 'npf_net', 'npf_gross', 'roa', 'bopo', 'fdr', 'cash_ratio'] %}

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
)

select
    metrics.bank_code,
    banks.bank_name,
    metrics.period,
    cast(year(metrics.period) as varchar) || '-Q' || cast(quarter(metrics.period) as varchar) as quarter
    {%- for metric in amounts %},
    metrics.{{ metric }} as {{ metric }}_rupiah
    {%- endfor %}
    {%- for metric in ratios %},
    metrics.{{ metric }} as {{ metric }}_persen
    {%- endfor %}
from metrics
inner join banks
    on metrics.bank_code = banks.bank_code
    and metrics.period = banks.period
