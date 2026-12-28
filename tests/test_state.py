"""When dbt has something to build, with a fake DynamoDB table."""

from unittest.mock import patch

import pytest

from bprs.state import DynamoState


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ({}, None),  # nothing loaded yet
        ({"silver_changed_at": "B"}, "B"),  # never built
        ({"silver_changed_at": "B", "built_from": "B", "built_with": "v1"}, None),
        ({"silver_changed_at": "B", "built_from": "A", "built_with": "v1"}, "B"),  # new data
        ({"silver_changed_at": "B", "built_from": "B", "built_with": "v0"}, "B"),  # new dbt code
    ],
)
def test_dbt_is_due_when_silver_or_dbt_changed(item, expected):
    with patch("boto3.resource") as resource:
        resource().Table().get_item.return_value = {"Item": item} if item else {}
        assert DynamoState("table").silver_to_build("v1") == expected
