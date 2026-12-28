select bank_code, period, npf_net_persen, npf_gross_persen
from {{ ref('fct_bank_quarter_metrics') }}
where npf_net_persen not between 0 and 100
    or npf_gross_persen not between 0 and 100
