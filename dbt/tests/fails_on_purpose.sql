-- Temporary: shows that a broken dbt change does not reach the live tables.
select bank_code from {{ ref('stg_report_line') }} limit 1
