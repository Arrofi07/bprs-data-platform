-- Our own ROA and BOPO need the 12 months before. They may only be empty in the first three
-- quarters of a bank, or up to a year after a quarter that OJK does not have.
select metrics.bank_code, metrics.period, metrics.roa_hitung_persen, metrics.bopo_hitung_persen
from {{ ref('fct_bank_quarter_metrics') }} as metrics
inner join {{ ref('fct_bank_quarter_metrics') }} as earlier
    on metrics.bank_code = earlier.bank_code
    and earlier.period between last_day_of_month(date_add('month', -12, metrics.period)) and metrics.period
where metrics.roa_hitung_persen is null or metrics.bopo_hitung_persen is null
group by 1, 2, 3, 4
having count(*) = 5
