-- Quarters checked by hand: clear mistakes must be marked, and unusual but correct values
-- must not. Old quarters, so OJK is not expected to change them.
with checked (bank_code, period, ratio, is_doubtful) as (
    values
        ('620005', date '2023-09-30', 'bopo', true),  -- 6.23%, the reports give about 92%
        ('620027', date '2024-12-31', 'roa', true),   -- 97.55%, the same number as its FDR
        ('620063', date '2020-03-31', 'kpmm', true),  -- all ratios are 0
        ('620029', date '2020-12-31', 'fdr', true),   -- 1.30%
        ('620080', date '2024-12-31', 'npf', true),   -- NPF net 965%
        ('620177', date '2024-06-30', 'roa', false)   -- positive in spite of a loss: 12 months
),

marks as (
    {% for ratio in ['npf', 'roa', 'bopo', 'kpmm', 'fdr'] %}
    select bank_code, period, '{{ ratio }}' as ratio, {{ ratio }}_meragukan as is_marked
    from {{ ref('fct_bank_quarter_metrics') }}
    {{ 'union all' if not loop.last }}
    {% endfor %}
)

select checked.*, marks.is_marked
from checked
left join marks
    on checked.bank_code = marks.bank_code
    and checked.period = marks.period
    and checked.ratio = marks.ratio
where marks.is_marked is null
    or marks.is_marked <> checked.is_doubtful
