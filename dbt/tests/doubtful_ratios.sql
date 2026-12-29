-- A warning, not an error: the published numbers are shown as they are, and the
-- dashboard marks these quarters.
{{ config(severity='warn') }}

select
    bank_code, period,
    npf_meragukan, npf_net_persen, npf_gross_persen, npf_gross_hitung_persen,
    roa_meragukan, roa_persen, roa_hitung_persen,
    bopo_meragukan, bopo_persen, bopo_hitung_persen,
    kpmm_meragukan, kpmm_persen,
    fdr_meragukan, fdr_persen
from {{ ref('fct_bank_quarter_metrics') }}
where rasio_meragukan
