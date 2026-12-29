-- A warning, not an error: the published numbers are shown as they are, and the
-- dashboard marks these quarters.
{{ config(severity='warn') }}

select bank_code, period, npf_net_persen, npf_gross_persen, npf_gross_hitung_persen
from {{ ref('fct_bank_quarter_metrics') }}
where rasio_meragukan
