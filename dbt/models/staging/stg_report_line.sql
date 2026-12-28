-- OJK reported in thousands of rupiah until Sept 2024 and in full rupiah since Dec 2024.
with lines as (
    select
        *,
        max(case when lower(account_label) = 'total aset' then line_no end)
            over (partition by bank_code, period, report_code) as total_aset_line_no
    from {{ source('silver', 'report_line') }}
)

select
    bank_code,
    period,
    report_code,
    line_no,
    account_label,
    account_key,
    -- lower case, single spaces: used to match lines to metrics
    trim(regexp_replace(lower(account_label), '\s+', ' ')) as account_label_clean,
    -- which half of the balance sheet; empty for the other reports
    case
        when report_code <> 'posisi_keuangan' then null
        when line_no <= total_aset_line_no then 'aset'
        else 'liabilitas_ekuitas'
    end as section,
    metric,
    case when unit = 'ribuan_rupiah' then value * 1000 else value end as value,
    case when unit = 'ribuan_rupiah' then 'rupiah' else unit end as unit,
    bank_name_in_report,
    source_file,
    ingested_at
from lines
