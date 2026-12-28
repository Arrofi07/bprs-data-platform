select bank_code, period, report_code, account_key, metric
from {{ ref('stg_report_line') }}
group by 1, 2, 3, 4, 5
having count(*) > 1
