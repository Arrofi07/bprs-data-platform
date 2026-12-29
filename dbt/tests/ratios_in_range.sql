-- Banks do publish impossible values, such as an NPF net of 965% (620080, 2024-Q4). They are
-- shown as published, but must be marked as doubtful.
select bank_code, period, npf_net_persen, npf_gross_persen
from {{ ref('fct_bank_quarter_metrics') }}
where (npf_net_persen not between 0 and 100 or npf_gross_persen not between 0 and 100)
    and not rasio_meragukan
