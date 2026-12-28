"""Remembers what happened to every bank-quarter, in DynamoDB (design.md §5.3)."""

from dataclasses import dataclass, field
from datetime import date, datetime

import boto3
from boto3.dynamodb.conditions import Key

STATUSES = ("loaded", "partial", "no_data", "failed", "unavailable")

# Two extra items in the same table, about the pipeline instead of a bank-quarter.
DBT_KEY = {"bank_code": "_pipeline", "period": "dbt"}
LAST_RUN_KEY = {"bank_code": "_pipeline", "period": "last_run"}


@dataclass(frozen=True)
class UnitState:
    status: str
    attempts: int  # in a row with this status
    last_attempt_at: datetime  # UTC, without time zone
    rows_loaded: int = 0
    hashes: dict[str, str] = field(default_factory=dict)  # report -> hash of its cell values
    reason: str = ""  # the last error, or why a unit is unavailable


class DynamoState:
    def __init__(self, table_name: str) -> None:
        self.table = boto3.resource("dynamodb").Table(table_name)

    def load(self, banks: list[str]) -> dict[tuple[str, date], UnitState]:
        states = {}
        for bank in banks:
            query = {"KeyConditionExpression": Key("bank_code").eq(bank), "ConsistentRead": True}
            while True:
                page = self.table.query(**query)
                for item in page["Items"]:
                    states[bank, date.fromisoformat(item["period"])] = UnitState(
                        status=item["status"],
                        attempts=int(item["attempts"]),
                        last_attempt_at=datetime.fromisoformat(item["last_attempt_at"]),
                        rows_loaded=int(item["rows_loaded"]),
                        hashes=item["hashes"],
                        reason=item["reason"],
                    )
                if "LastEvaluatedKey" not in page:
                    break
                query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        return states

    def save(self, bank: str, period: date, state: UnitState, silver_changed: bool) -> None:
        """Write the state and, together with it, the note that dbt has something to do."""
        name = self.table.name
        writes = [
            {
                "Put": {
                    "TableName": name,
                    "Item": {
                        "bank_code": bank,
                        "period": period.isoformat(),
                        "status": state.status,
                        "attempts": state.attempts,
                        "last_attempt_at": state.last_attempt_at.isoformat(),
                        "rows_loaded": state.rows_loaded,
                        "hashes": state.hashes,
                        "reason": state.reason,
                    },
                }
            }
        ]
        if silver_changed:
            writes.append(
                {
                    "Update": {
                        "TableName": name,
                        "Key": DBT_KEY,
                        "UpdateExpression": "SET silver_changed_at = :now",
                        "ExpressionAttributeValues": {":now": state.last_attempt_at.isoformat()},
                    }
                }
            )
        self.table.meta.client.transact_write_items(TransactItems=writes)

    def silver_to_build(self, dbt_version: str) -> str | None:
        """The version of silver to build, or None if gold is up to date."""
        item = self.table.get_item(Key=DBT_KEY, ConsistentRead=True).get("Item", {})
        silver = item.get("silver_changed_at")
        built = (item.get("built_from"), item.get("built_with"))
        return silver if built != (silver, dbt_version) else None

    def save_built(self, silver_version: str, dbt_version: str) -> None:
        """Call this only after a successful build, with the versions read before it."""
        self.table.update_item(
            Key=DBT_KEY,
            UpdateExpression="SET built_from = :silver, built_with = :dbt",
            ExpressionAttributeValues={":silver": silver_version, ":dbt": dbt_version},
        )

    def save_heartbeat(self, now: datetime) -> None:
        """Shows that a run reached its end, whether it was successful or not."""
        self.table.put_item(Item=LAST_RUN_KEY | {"finished_at": now.isoformat()})
