-- Single gaps come from incomplete reports at OJK. More than 5% means that our own
-- calculation broke. A share, so that adding banks does not reach the limit by itself.
select count(*) as quarters, count_if(npf_gross_hitung_persen is null) as empty_quarters
from {{ ref('fct_bank_quarter_metrics') }}
having count_if(npf_gross_hitung_persen is null) > 0.05 * count(*)
