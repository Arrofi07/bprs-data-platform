"""Remembers what happened to every bank-quarter, in DynamoDB (design.md §5.3)."""

from dataclasses import dataclass, field
from datetime import date, datetime

import boto3
from boto3.dynamodb.conditions import Key

STATUSES = ("loaded", "partial", "no_data", "failed", "unavailable")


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
                        "Key": {"bank_code": "_pipeline", "period": "dbt"},
                        "UpdateExpression": "SET silver_changed_at = :now",
                        "ExpressionAttributeValues": {":now": state.last_attempt_at.isoformat()},
                    }
                }
            )
        self.table.meta.client.transact_write_items(TransactItems=writes)
