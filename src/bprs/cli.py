"""Command line.

bprs fetch --bank 620004 --name "PT Bank ..." --period 2023-09
bprs parse --bank 620004 --period 2023-09

Files go to the local `data` folder, or to S3 with --data s3://<bucket>/dev.
"""

import argparse
import calendar
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path

from bprs.extract import REPORT_TYPES, fetch_report, new_session
from bprs.parse import CORE_REPORTS, LAYOUTS, parse_report
from bprs.silver import SilverRow, to_csv, to_parquet
from bprs.storage import open_storage


def quarter_end(text: str) -> date:
    try:
        year, month = (int(part) for part in text.split("-"))
        if month not in (3, 6, 9, 12):
            raise ValueError
        return date(year, month, calendar.monthrange(year, month)[1])
    except ValueError:
        raise argparse.ArgumentTypeError("use YYYY-MM with month 03, 06, 09 or 12") from None


def unit_key(layer: str, period: date, bank: str, file: str) -> str:
    return f"{layer}/period={period}/bank={bank}/{file}"


def fetch(args: argparse.Namespace) -> None:
    storage = open_storage(args.data)
    session = new_session()
    for report in args.report or REPORT_TYPES:
        content = fetch_report(
            session, args.bank, args.name, args.period.year, args.period.month, report
        )
        if content is None:
            print(f"{report:16} no report")
            continue
        key = unit_key("bronze/ojk_bprs", args.period, args.bank, f"{report}.xlsx")
        storage.write(key, content)
        print(f"{report:16} {len(content):>7,} bytes  {storage.path(key)}")


def parse(args: argparse.Namespace) -> None:
    storage = open_storage(args.data)
    now = datetime.now(UTC).replace(tzinfo=None)
    rows: list[SilverRow] = []
    for report in LAYOUTS:
        key = unit_key("bronze/ojk_bprs", args.period, args.bank, f"{report}.xlsx")
        try:
            content = storage.read(key)
        except FileNotFoundError:
            if report in CORE_REPORTS:
                raise SystemExit(f"{storage.path(key)} not found: run `bprs fetch` first") from None
            print(f"{report:16} no file, skipped")
            continue
        lines = parse_report(content, report, args.bank, args.period)
        print(f"{report:16} {len(lines):>3} rows")
        rows += [
            SilverRow(**asdict(line), source_file=storage.path(key), ingested_at=now)
            for line in lines
        ]

    key = unit_key("silver/report_line", args.period, args.bank, "data.parquet")
    storage.write(key, to_parquet(rows))
    print(f"{'total':16} {len(rows):>3} rows  {storage.path(key)}")
    if args.csv:
        Path(args.csv).write_text(to_csv(rows), encoding="utf-8", newline="")
        print(f"{'csv copy':16} {args.csv}")


def main() -> None:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--bank", required=True, help="OJK bank code, e.g. 620004")
    shared.add_argument("--period", required=True, type=quarter_end, help="quarter, e.g. 2023-09")
    shared.add_argument("--data", default="data", help="local folder or s3://<bucket>/<env>")

    parser = argparse.ArgumentParser(prog="bprs")
    commands = parser.add_subparsers(required=True)
    cmd = commands.add_parser("fetch", parents=[shared], help="download reports from OJK")
    cmd.add_argument("--name", required=True, help="bank name exactly as registered at OJK")
    cmd.add_argument("--report", action="append", choices=REPORT_TYPES, help="default: all")
    cmd.set_defaults(run=fetch)
    cmd = commands.add_parser("parse", parents=[shared], help="turn reports into one table")
    cmd.add_argument("--csv", help="also save a CSV copy to this local file")
    cmd.set_defaults(run=parse)
    args = parser.parse_args()
    args.run(args)
