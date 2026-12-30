"""Takes one bank-quarter from OJK to silver and records the result."""

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from io import BytesIO
from typing import Protocol

import requests
from openpyxl import load_workbook

from bprs.config import Http
from bprs.extract import REPORT_TYPES, fetch_report, new_session
from bprs.parse import CORE_REPORTS, LAYOUTS, parse_report
from bprs.planner import Unit
from bprs.silver import SilverRow, to_parquet
from bprs.state import UnitState
from bprs.storage import Storage

# So many failures in a row mean OJK or the connection is down, not the bank-quarter.
MAX_FAILURES_IN_A_ROW = 3

Source = Callable[[str, date, str], bytes | None]  # bank, period, report -> .xlsx


class StateStore(Protocol):
    def save(self, bank: str, period: date, state: UnitState, silver_changed: bool) -> None: ...


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def bronze_key(bank: str, period: date, report: str) -> str:
    return f"bronze/ojk_bprs/period={period}/bank={bank}/{report}.xlsx"


def silver_key(bank: str, period: date) -> str:
    return f"silver/report_line/period={period}/bank={bank}/data.parquet"


class OjkSource:
    """Downloads one report at a time, with pauses and a few retries."""

    def __init__(self, banks: dict[str, str], http: Http) -> None:
        self.banks, self.http, self.session = banks, http, new_session()

    def __call__(self, bank: str, period: date, report: str) -> bytes | None:
        for attempt in range(1, self.http.retries + 1):
            try:
                content = fetch_report(
                    self.session,
                    bank,
                    self.banks[bank],
                    period.year,
                    period.month,
                    report,
                    self.http.request_delay_seconds,
                    self.http.timeout_seconds,
                )
            except (requests.RequestException, ValueError):
                if attempt == self.http.retries:
                    raise
            else:
                # OJK sometimes answers without a report by mistake, so ask twice.
                if content is not None or attempt >= min(2, self.http.retries):
                    return content
            time.sleep(5 * attempt)
        return None


def content_hash(content: bytes) -> str:
    """Hash of the cell values: the file itself differs with every download."""
    sheet = load_workbook(BytesIO(content), data_only=True).active
    values = [row for row in sheet.iter_rows(values_only=True)]
    return hashlib.sha256(json.dumps(values, default=str).encode()).hexdigest()


def to_silver(
    content: bytes, report: str, bank: str, period: date, source_file: str, now: datetime
) -> list[SilverRow]:
    return [
        SilverRow(**asdict(line), source_file=source_file, ingested_at=now)
        for line in parse_report(content, report, bank, period)
    ]


def is_usable(content: bytes, report: str, bank: str, period: date) -> bool:
    """False for a file worth asking OJK for again: damaged, the wrong one, or without rows."""
    try:
        if report not in LAYOUTS:  # stored, but not parsed
            return bool(content_hash(content))
        return bool(parse_report(content, report, bank, period)) or report not in CORE_REPORTS
    except Exception:
        return False


def process_unit(
    unit: Unit, previous: UnitState | None, storage: Storage, source: Source
) -> tuple[UnitState, bool]:
    """Return the new state and whether silver changed."""
    bank, period = unit.bank_code, unit.period
    recheck = unit.reason == "recheck"
    contents = {}
    for report in REPORT_TYPES:
        key = bronze_key(bank, period, report)
        saved = None
        if not recheck:  # keep what an interrupted or incomplete earlier run downloaded
            try:
                saved = storage.read(key)
            except FileNotFoundError:
                pass
        if saved is not None and is_usable(saved, report, bank, period):
            content = saved
        else:
            content = source(bank, period, report)
            if content is None:
                content = saved
            elif not recheck:
                storage.write(key, content)
        if content is not None:
            contents[report] = content

    now = utc_now()
    hashes = {report: content_hash(content) for report, content in contents.items()}
    if recheck:
        # An empty core report is no correction, so it must not replace good data either.
        empty = {
            report
            for report in contents.keys() & set(CORE_REPORTS)
            if not parse_report(contents[report], report, bank, period)
        }
        missing = (previous.hashes.keys() - hashes.keys()) | empty
        if missing or hashes == previous.hashes:
            note = (
                f"recheck: missing or empty at OJK: {', '.join(sorted(missing))}" if missing else ""
            )
            kept = UnitState(
                "loaded",
                previous.attempts + 1,
                now,
                previous.rows_loaded,
                previous.hashes,
                note,
            )
            return kept, False

    if not contents:
        return _next_state(previous, "no_data", now, reason="OJK returned no report"), False

    if not recheck and previous and hashes == previous.hashes:  # a retry found nothing new
        return replace(previous, attempts=previous.attempts + 1, last_attempt_at=now), False

    # Parse everything before writing, so that a bad file replaces nothing.
    rows, empty = [], []
    for report in LAYOUTS:
        if report in contents:
            path = storage.path(bronze_key(bank, period, report))
            found = to_silver(contents[report], report, bank, period, path, now)
            rows += found
            if not found and report in CORE_REPORTS:
                empty.append(report)
    if recheck:
        for report, content in contents.items():
            storage.write(bronze_key(bank, period, report), content)
    if rows:
        storage.write(silver_key(bank, period), to_parquet(rows))

    problems = [f"no {report}" for report in REPORT_TYPES if report not in contents]
    problems += [f"{report} is empty" for report in empty]
    status = "partial" if problems else "loaded"
    reason = ", ".join(problems)
    return _next_state(previous, status, now, len(rows), hashes, reason), bool(rows)


def _next_state(
    previous: UnitState | None,
    status: str,
    now: datetime,
    rows: int = 0,
    hashes: dict[str, str] | None = None,
    reason: str = "",
) -> UnitState:
    attempts = previous.attempts + 1 if previous and previous.status == status else 1
    return UnitState(status, attempts, now, rows, hashes or {}, reason)


def run_unit(
    unit: Unit,
    previous: UnitState | None,
    storage: Storage,
    state_store: StateStore,
    source: Source,
) -> tuple[UnitState, Exception | None]:
    """Process one unit and save its state. Return the state and, if it failed, the error."""
    error = None
    try:
        state, changed = process_unit(unit, previous, storage, source)
    except Exception as caught:  # one bad bank-quarter must not stop the others
        error, changed = caught, False
        state = _next_state(previous, "failed", utc_now(), reason=repr(error)[:500])
        if unit.reason == "recheck":  # the loaded data is still there and still right
            state = replace(previous, reason=f"recheck failed: {error!r}"[:500])
    state_store.save(unit.bank_code, unit.period, state, changed)
    return state, error


def run_units(
    units: list[Unit],
    states: dict[tuple[str, date], UnitState],
    storage: Storage,
    state_store: StateStore,
    source: Source,
) -> bool:
    """Process the units one by one, saving the state after each. True if none failed."""
    failures = failures_in_a_row = 0
    for number, unit in enumerate(units, start=1):
        started = time.monotonic()
        previous = states.get((unit.bank_code, unit.period))
        state, error = run_unit(unit, previous, storage, state_store, source)
        failures += bool(error)
        failures_in_a_row = failures_in_a_row + 1 if error else 0
        print(
            f"[{number}/{len(units)}] {unit.bank_code} {unit.period} {unit.reason}: "
            f"{state.status}, {state.rows_loaded} rows, {time.monotonic() - started:.0f}s"
            + (f" ({state.reason})" if state.reason else ""),
            flush=True,
        )
        if failures_in_a_row == MAX_FAILURES_IN_A_ROW:
            print("Stopped: too many failures in a row. OJK may be down; try again later.")
            break
    print(f"Done: {number if units else 0} of {len(units)} processed, {failures} failed")
    return failures == 0
