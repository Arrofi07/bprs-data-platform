-- Each metric must match exactly the expected lines. Catches OJK renaming a line.
select *
from {{ ref('int_metric_values') }}
where matched_lines <> expected_lines
    and (required or matched_lines > 0)
