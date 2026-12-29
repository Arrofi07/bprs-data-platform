-- A rank must equal 1 + the number of better banks in the same group and quarter, counted
-- here in a different way. It must exist exactly when at least 5 banks have a value.
{% set ranked = {'npf_gross': '<', 'roa': '>', 'bopo': '<'} %}

with metrics as (
    select * from {{ ref('fct_bank_quarter_metrics') }}
)
{% for name, better in ranked.items() %}
select
    '{{ name }}' as ratio,
    one.bank_code,
    one.period,
    max(one.{{ name }}_peringkat) as rank_in_table,
    count_if(other.{{ name }}_hitung_persen {{ better }} one.{{ name }}_hitung_persen) + 1 as expected_rank,
    count(other.{{ name }}_hitung_persen) as banks
from metrics as one
inner join metrics as other
    on one.period = other.period
    and one.size_group = other.size_group
group by 1, 2, 3
having max(one.{{ name }}_jumlah_bank) <> count(other.{{ name }}_hitung_persen)
    or coalesce(max(one.{{ name }}_peringkat), -1) <> case
        when max(one.{{ name }}_hitung_persen) is not null and count(other.{{ name }}_hitung_persen) >= 5
            then count_if(other.{{ name }}_hitung_persen {{ better }} one.{{ name }}_hitung_persen) + 1
        else -1
    end
{{ 'union all' if not loop.last }}
{% endfor %}
