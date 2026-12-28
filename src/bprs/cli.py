"""Command line.

bprs fetch --bank 620004 --name "PT Bank ..." --period 2023-09
bprs parse --bank 620004 --period 2023-09
"""

import argparse
import calendar
import csv
from dataclasses import asdict, fields
from datetime import date
from pathlib import Path

from bprs.extract import REPORT_TYPES, fetch_report, new_session
from bprs.parse import COLUMNS, ReportLine, parse_report


def quarter_end(text: str) -> date:
    try:
        year, month = (int(part) for part in text.split("-"))
        if month not in (3, 6, 9, 12):
            raise ValueError
        return date(year, month, calendar.monthrange(year, month)[1])
    except ValueError:
        raise argparse.ArgumentTypeError("use YYYY-MM with month 03, 06, 09 or 12") from None


def unit_folder(root: str, layer: str, period: date, bank: str) -> Path:
    return Path(root) / layer / f"period={period}" / f"bank={bank}"


def fetch(args: argparse.Namespace) -> None:
    folder = unit_folder(args.data, "bronze/ojk_bprs", args.period, args.bank)
    folder.mkdir(parents=True, exist_ok=True)
    session = new_session()
    for report in args.report or REPORT_TYPES:
        content = fetch_report(
            session, args.bank, args.name, args.period.year, args.period.month, report
        )
        if content is None:
            print(f"{report:16} no report")
            continue
        path = folder / f"{report}.xlsx"
        path.write_bytes(content)
        print(f"{report:16} {len(content):>7,} bytes  {path}")


def parse(args: argparse.Namespace) -> None:
    source = unit_folder(args.data, "bronze/ojk_bprs", args.period, args.bank)
    lines: list[ReportLine] = []
    for report in COLUMNS:
        path = source / f"{report}.xlsx"
        if not path.exists():
            raise SystemExit(f"{path} not found: run `bprs fetch` first")
        found = parse_report(path.read_bytes(), report, args.bank, args.period)
        print(f"{report:16} {len(found):>3} rows")
        lines += found

    folder = unit_folder(args.data, "silver/report_line", args.period, args.bank)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "data.csv"
    with target.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, [f.name for f in fields(ReportLine)])
        writer.writeheader()
        writer.writerows(asdict(line) for line in lines)
    print(f"{'total':16} {len(lines):>3} rows  {target}")


def main() -> None:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--bank", required=True, help="OJK bank code, e.g. 620004")
    shared.add_argument("--period", required=True, type=quarter_end, help="quarter, e.g. 2023-09")
    shared.add_argument("--data", default="data", help="data folder")

    parser = argparse.ArgumentParser(prog="bprs")
    commands = parser.add_subparsers(required=True)
    cmd = commands.add_parser("fetch", parents=[shared], help="download reports from OJK")
    cmd.add_argument("--name", required=True, help="bank name exactly as registered at OJK")
    cmd.add_argument("--report", action="append", choices=REPORT_TYPES, help="default: all")
    cmd.set_defaults(run=fetch)
    cmd = commands.add_parser("parse", parents=[shared], help="turn reports into one table")
    cmd.set_defaults(run=parse)
    args = parser.parse_args()
    args.run(args)
