-- fct_report_line must have as many rows as silver after joining dim_account: fewer means
-- a line without an account, more means an account that exists twice.
with joined as (
    select count(*) as row_count
    from {{ ref('fct_report_line') }} as lines
    inner join {{ ref('dim_account') }} as accounts
        on lines.report_code = accounts.report_code
        and lines.account_key = accounts.account_key
),

silver as (
    select count(*) as row_count
    from {{ source('silver', 'report_line') }}
)

select joined.row_count as joined_rows, silver.row_count as silver_rows
from joined
cross join silver
where joined.row_count <> silver.row_count
