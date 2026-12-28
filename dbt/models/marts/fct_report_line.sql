-- Every published value, amounts in full rupiah. Join dim_account for the account names.
select
    bank_code,
    period,
    report_code,
    account_key,
    metric,
    line_no,
    value,
    unit,
    source_file,
    cast(ingested_at as timestamp(6)) as ingested_at -- the precision Iceberg needs
from {{ ref('stg_report_line') }}
