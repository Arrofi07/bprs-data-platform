-- Total assets must exist and equal total liabilities and equity.
with totals as (
    select
        bank_code,
        period,
        max(case when metric = 'total_aset' then value end) as assets,
        max(case when metric = 'total_liabilitas_ekuitas' then value end) as liabilities_equity
    from {{ ref('int_metric_values') }}
    group by 1, 2
)

select *
from totals
where assets is null
    or liabilities_equity is null
    or assets <> liabilities_equity
