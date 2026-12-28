"""Write parsed rows as the silver table `report_line` (design.md §5.2)."""

import csv
import io
from dataclasses import asdict, dataclass, fields
from datetime import datetime

import pyarrow as pa
import pyarrow.parquet as pq

from bprs.parse import ReportLine

# bank_code and period are not in the file: they are partitions, read from the folder name.
SCHEMA = pa.schema(
    [
        ("report_code", pa.string()),
        ("line_no", pa.int32()),
        ("account_label", pa.string()),
        ("account_key", pa.string()),
        ("metric", pa.string()),
        ("value", pa.float64()),
        ("unit", pa.string()),
        ("bank_name_in_report", pa.string()),
        ("source_file", pa.string()),
        ("ingested_at", pa.timestamp("ms")),
    ]
)


@dataclass(frozen=True)
class SilverRow(ReportLine):
    source_file: str
    ingested_at: datetime  # UTC, without time zone


def to_parquet(rows: list[SilverRow]) -> bytes:
    records = [{name: getattr(row, name) for name in SCHEMA.names} for row in rows]
    buffer = io.BytesIO()
    pq.write_table(pa.Table.from_pylist(records, schema=SCHEMA), buffer)
    return buffer.getvalue()


def to_csv(rows: list[SilverRow]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, [f.name for f in fields(SilverRow)])
    writer.writeheader()
    writer.writerows(asdict(row) for row in rows)
    return buffer.getvalue()
