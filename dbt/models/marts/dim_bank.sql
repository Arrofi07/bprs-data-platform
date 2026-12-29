-- One row per bank, with the name from its latest report and its size group.
-- The group follows from the latest total assets and counts for all quarters. Otherwise a
-- bank near a limit would change group, and its rank would jump for no real reason.
with banks as (
    select
        bank_code,
        max_by(bank_name_in_report, period) as bank_name,
        min(period) as first_period,
        max(period) as latest_period,
        count(distinct period) as quarters_loaded
    from {{ ref('stg_report_line') }}
    group by 1
),

latest_assets as (
    select bank_code, max_by(value, period) as total_aset
    from {{ ref('int_metric_values') }}
    where metric = 'total_aset'
    group by 1
)

select
    banks.bank_code,
    banks.bank_name,
    size_groups.size_group,
    banks.first_period,
    banks.latest_period,
    banks.quarters_loaded
from banks
inner join latest_assets
    on banks.bank_code = latest_assets.bank_code
left join {{ ref('size_groups') }} as size_groups
    on latest_assets.total_aset >= size_groups.assets_from_rupiah
    and (size_groups.assets_below_rupiah is null or latest_assets.total_aset < size_groups.assets_below_rupiah)
