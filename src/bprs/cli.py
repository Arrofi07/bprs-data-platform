"""Command line.

bprs fetch --bank 620004 --name "PT Bank ..." --period 2023-09
bprs parse --bank 620004 --period 2023-09

bprs plan --data s3://<bucket>/dev                 show what is loaded and what is due
bprs run --data s3://<bucket>/dev --limit 5        download and load what is due
bprs transform --data s3://<bucket>/dev            build gold with dbt if something changed
bprs reminder --data s3://<bucket>/dev             list what should be loaded, for the reminder

`fetch` and `parse` use the local `data` folder unless --data points to S3. The others use
the notes in DynamoDB, so they need S3.
"""

import argparse
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from bprs.config import load_config
from bprs.extract import REPORT_TYPES, fetch_report, new_session
from bprs.parse import CORE_REPORTS, LAYOUTS
from bprs.periods import quarter_end
from bprs.pipeline import OjkSource, bronze_key, run_units, silver_key, to_silver, utc_now
from bprs.planner import due_units, eligible_periods
from bprs.reminder import reminder_text, units_to_mention
from bprs.silver import SilverRow, to_csv, to_parquet
from bprs.state import STATUSES, DynamoState
from bprs.storage import open_storage
from bprs.transform import build_gold


def period_argument(text: str) -> date:
    try:
        return quarter_end(text)
    except ValueError:
        raise argparse.ArgumentTypeError("use YYYY-MM with month 03, 06, 09 or 12") from None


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
        key = bronze_key(args.bank, args.period, report)
        storage.write(key, content)
        print(f"{report:16} {len(content):>7,} bytes  {storage.path(key)}")


def parse(args: argparse.Namespace) -> None:
    storage = open_storage(args.data)
    now = utc_now()
    rows: list[SilverRow] = []
    for report in LAYOUTS:
        key = bronze_key(args.bank, args.period, report)
        try:
            content = storage.read(key)
        except FileNotFoundError:
            if report in CORE_REPORTS:
                raise SystemExit(f"{storage.path(key)} not found: run `bprs fetch` first") from None
            print(f"{report:16} no file, skipped")
            continue
        found = to_silver(content, report, args.bank, args.period, storage.path(key), now)
        print(f"{report:16} {len(found):>3} rows")
        rows += found

    key = silver_key(args.bank, args.period)
    storage.write(key, to_parquet(rows))
    print(f"{'total':16} {len(rows):>3} rows  {storage.path(key)}")
    if args.csv:
        Path(args.csv).write_text(to_csv(rows), encoding="utf-8", newline="")
        print(f"{'csv copy':16} {args.csv}")


def open_state(location: str) -> DynamoState:
    """The table belongs to the environment: s3://<bucket>/dev -> bprs_dev_ingestion_state."""
    if not location.startswith("s3://"):
        raise SystemExit("--data must be s3://<bucket>/<env>")
    return DynamoState(f"bprs_{location.rstrip('/').rsplit('/', 1)[1]}_ingestion_state")


def due_for(args: argparse.Namespace, config, states) -> list:
    return [
        unit for unit in due_units(config, states, utc_now()) if args.bank in (None, unit.bank_code)
    ]


def plan(args: argparse.Namespace) -> None:
    config = load_config()
    states = open_state(args.data).load(list(config.banks))
    periods = eligible_periods(config, utc_now().date())
    print(f"{len(periods)} quarters expected per bank: {periods[0]} to {periods[-1]}\n")
    for bank, name in config.banks.items():
        if args.bank not in (None, bank):
            continue
        counts = Counter(state.status for (code, _), state in states.items() if code == bank)
        summary = ", ".join(f"{counts[status]} {status}" for status in STATUSES if counts[status])
        print(f"{bank} {name}\n       {summary or 'nothing loaded yet'}")
        for (code, period), state in sorted(states.items()):
            if code == bank and state.status != "loaded":
                print(f"       {period} {state.status}: {state.reason}")
    due = due_for(args, config, states)
    print(f"\n{len(due)} due" + (", next:" if due else ""))
    for unit in due[:10]:
        print(f"  {unit.bank_code} {unit.period} ({unit.reason})")


def run(args: argparse.Namespace) -> None:
    config = load_config()
    state = open_state(args.data)
    states = state.load(list(config.banks))
    units = due_for(args, config, states)[: args.limit or config.max_units_per_run]
    source = OjkSource(config.banks, config.http)
    if not run_units(units, states, open_storage(args.data), state, source):
        raise SystemExit(1)


def transform(args: argparse.Namespace) -> None:
    state = open_state(args.data)
    try:
        build_gold(state, args.data.rstrip("/").rsplit("/", 1)[1], Path("dbt"), load_config().banks)
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    finally:
        state.save_heartbeat(utc_now())


def reminder(args: argparse.Namespace) -> None:
    config = load_config()
    states = open_state(args.data).load(list(config.banks))
    print(reminder_text(config, units_to_mention(config, states, args.date or utc_now())))


def main() -> None:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--bank", required=True, help="OJK bank code, e.g. 620004")
    shared.add_argument(
        "--period", required=True, type=period_argument, help="quarter, e.g. 2023-09"
    )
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
    for name, action, text in (
        ("plan", plan, "show what is loaded and what is due"),
        ("run", run, "download and load what is due"),
    ):
        cmd = commands.add_parser(name, help=text)
        cmd.add_argument("--data", required=True, help="s3://<bucket>/<env>")
        cmd.add_argument("--bank", help="only this bank")
        if name == "run":
            cmd.add_argument("--limit", type=int, help="at most this many bank-quarters")
        cmd.set_defaults(run=action)
    cmd = commands.add_parser("transform", help="build gold with dbt if something changed")
    cmd.add_argument("--data", required=True, help="s3://<bucket>/<env>")
    cmd.set_defaults(run=transform)
    cmd = commands.add_parser("reminder", help="list what should be loaded, as an issue text")
    cmd.add_argument("--data", required=True, help="s3://<bucket>/<env>")
    cmd.add_argument(
        "--date", type=datetime.fromisoformat, help="pretend it is this day, e.g. 2027-03-02"
    )
    cmd.set_defaults(run=reminder)
    args = parser.parse_args()
    args.run(args)
