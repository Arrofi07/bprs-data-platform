"""Processing bank-quarters with a local folder, a fake state table and a fake OJK."""

from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook

from bprs.pipeline import bronze_key, run_units, silver_key
from bprs.planner import Unit
from bprs.state import UnitState
from bprs.storage import LocalStorage

FIXTURES = Path(__file__).parent / "fixtures"
BANK, PERIOD = "620004", date(2023, 9, 30)
KEY = (BANK, PERIOD)


class FakeState(dict):
    def save(self, bank, period, state, silver_changed):
        self[bank, period] = state
        self.silver_changed = silver_changed


class FakeOjk:
    def __init__(self, missing=(), broken=(), instead=None):
        self.missing, self.broken, self.calls = missing, broken, []
        self.instead = instead or {}  # report -> other file content

    def __call__(self, bank, period, report):
        self.calls.append(report)
        if report in self.broken:
            raise ConnectionError("OJK is down")
        if report in self.missing:
            return None
        if report in self.instead:
            return self.instead[report]
        name = "kontinjensi" if report == "info_lainnya" else report  # any valid .xlsx
        return (FIXTURES / f"{PERIOD}_{name}.xlsx").read_bytes()


def without_rows(report):
    """The report as OJK shows it when the bank has not filled it in: only the headers."""
    book = load_workbook(FIXTURES / f"{PERIOD}_{report}.xlsx")
    sheet = book.active
    for row in sheet.iter_rows():
        if any(cell.value == "Jenis Rasio" for cell in row):
            sheet.delete_rows(row[0].row + 1, sheet.max_row)
            break
    file = BytesIO()
    book.save(file)
    return file.getvalue()


@pytest.fixture
def world(tmp_path):
    return LocalStorage(str(tmp_path)), FakeState()


def run(world, ojk, reason="new", units=None):
    storage, states = world
    return run_units(units or [Unit(BANK, PERIOD, reason)], states, storage, states, ojk)


def test_complete_unit_is_loaded(world):
    assert run(world, FakeOjk())
    storage, states = world
    assert states[KEY].status == "loaded" and states[KEY].rows_loaded == 326
    assert states.silver_changed and storage.read(silver_key(*KEY))


@pytest.mark.parametrize(
    ("missing", "status"),
    [
        (["rasio"], "partial"),
        (["zakat_wakaf"], "partial"),
        ([p.stem.split("_", 1)[1] for p in FIXTURES.glob("2023*")] + ["info_lainnya"], "no_data"),
    ],
)
def test_missing_reports(world, missing, status):
    assert run(world, FakeOjk(missing=missing))
    assert world[1][KEY].status == status


def test_interrupted_unit_keeps_its_downloads(world):
    assert not run(world, FakeOjk(broken=["kualitas_aset"]))
    assert world[1][KEY].status == "failed" and "OJK is down" in world[1][KEY].reason
    second = FakeOjk()
    assert run(world, second, "retry")
    assert world[1][KEY].status == "loaded" and world[1][KEY].attempts == 1
    assert "posisi_keuangan" not in second.calls and "kualitas_aset" in second.calls


WRONG_QUARTER = (FIXTURES / "2024-12-31_rasio.xlsx").read_bytes()


@pytest.mark.parametrize(
    ("content", "status"),
    [(WRONG_QUARTER, "failed"), (b"PK damaged", "failed"), (without_rows("rasio"), "partial")],
)
def test_retry_asks_again_for_a_file_that_cannot_be_used(world, content, status):
    run(world, FakeOjk(instead={"rasio": content}))
    assert world[1][KEY].status == status
    again = FakeOjk()
    assert run(world, again, "retry")
    assert again.calls == ["rasio"]  # the good files are kept
    assert world[1][KEY].status == "loaded" and world[1][KEY].rows_loaded == 326


def test_unusable_file_stays_unusable_if_ojk_has_nothing_better(world):
    run(world, FakeOjk(instead={"rasio": without_rows("rasio")}))
    assert run(world, FakeOjk(missing=["rasio"]), "retry")
    assert world[1][KEY].status == "partial" and world[1][KEY].reason == "rasio is empty"
    assert world[1][KEY].attempts == 2 and not world[1].silver_changed


def test_retry_that_finds_nothing_new_writes_nothing(world):
    run(world, FakeOjk(missing=["rasio"]))
    world[0].write(silver_key(*KEY), b"untouched")
    assert run(world, FakeOjk(missing=["rasio"]), "retry")
    assert world[1][KEY].status == "partial" and world[1][KEY].attempts == 2
    assert not world[1].silver_changed and world[0].read(silver_key(*KEY)) == b"untouched"
    assert run(world, FakeOjk(), "retry")  # now the report is there
    assert world[1][KEY].status == "loaded" and world[1].silver_changed


def test_recheck_without_changes_writes_nothing(world):
    run(world, FakeOjk())
    world[0].write(silver_key(*KEY), b"untouched")
    assert run(world, FakeOjk(), "recheck")
    assert not world[1].silver_changed and world[0].read(silver_key(*KEY)) == b"untouched"


@pytest.mark.parametrize(
    "ojk",
    [
        FakeOjk(missing=["rasio"]),
        FakeOjk(broken=["rasio"]),
        FakeOjk(instead={"rasio": without_rows("rasio")}),
        FakeOjk(instead={"rasio": WRONG_QUARTER}),
    ],
)
def test_failed_recheck_keeps_the_loaded_data(world, ojk):
    run(world, FakeOjk())
    before = world[0].read(bronze_key(*KEY, "rasio"))
    run(world, ojk, "recheck")
    assert world[1][KEY].status == "loaded" and world[1][KEY].rows_loaded == 326
    assert world[0].read(bronze_key(*KEY, "rasio")) == before and not world[1].silver_changed


def test_recheck_with_a_correction_replaces_the_data(world):
    run(world, FakeOjk())
    old = world[1][KEY]
    world[1][KEY] = UnitState("loaded", 1, datetime(2026, 1, 1), 326, old.hashes | {"rasio": "x"})
    assert run(world, FakeOjk(), "recheck")
    assert world[1].silver_changed and world[1][KEY].hashes == old.hashes


def test_run_stops_when_ojk_is_down(world):
    units = [Unit(BANK, date(year, 3, 31), "new") for year in range(2020, 2026)]
    ojk = FakeOjk(broken=["posisi_keuangan"])
    assert not run(world, ojk, units=units)
    assert len(ojk.calls) == 3 and len(world[1]) == 3
