select bank_code, period
from {{ ref('fct_bank_quarter_metrics') }}
group by 1, 2
having count(*) > 1
