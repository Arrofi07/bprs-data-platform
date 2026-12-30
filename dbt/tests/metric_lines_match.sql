-- Each metric must match exactly the expected lines. Catches OJK renaming a line.
-- Exception: single ratio reports at OJK are incomplete, such as 620115 in 2022-Q4, which
-- ends before FDR and cash ratio. A published ratio may therefore be missing at up to 10% of
-- the banks in a quarter. A renamed line would be missing at all of them.
with counted as (
    select
        metric_values.*,
        definitions.report_code,
        count_if(metric_values.matched_lines = 0) over (
            partition by metric_values.metric, metric_values.period
        ) as banks_without,
        count(*) over (partition by metric_values.metric, metric_values.period) as banks
    from {{ ref('int_metric_values') }} as metric_values
    inner join {{ ref('metric_definitions') }} as definitions
        on metric_values.metric = definitions.metric
)

select *
from counted
where matched_lines <> expected_lines
    and (required or matched_lines > 0)
    and not (report_code = 'rasio' and matched_lines = 0 and banks_without <= 0.1 * banks)
