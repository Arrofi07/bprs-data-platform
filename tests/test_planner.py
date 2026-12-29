from datetime import date, datetime, timedelta

import pytest

from bprs.config import load_config
from bprs.planner import due_units, eligible_periods
from bprs.state import UnitState

CONFIG = load_config()
NOW = datetime(2026, 12, 28, 12)
OLD, RECENT = date(2020, 3, 31), date(2026, 9, 30)


def test_a_quarter_is_expected_sixty_days_after_it_ends():
    assert len(eligible_periods(CONFIG, NOW.date())) == 27
    assert eligible_periods(CONFIG, date(2027, 2, 28))[-1] == RECENT
    assert eligible_periods(CONFIG, date(2027, 3, 1))[-1] == date(2026, 12, 31)


def due(status, days_ago, attempts=1, period=OLD):
    """The reason the unit is due, or None. All other units are marked unavailable."""
    everything = {
        (bank, p): UnitState("unavailable", 1, NOW)
        for bank in CONFIG.banks
        for p in eligible_periods(CONFIG, NOW.date())
    }
    everything["620004", period] = UnitState(status, attempts, NOW - timedelta(days=days_ago))
    units = due_units(CONFIG, everything, NOW)
    return units[0].reason if units else None


@pytest.mark.parametrize(
    ("status", "days_ago", "attempts", "expected"),
    [
        ("failed", 0, 3, "retry"),
        ("failed", 6, 4, None),
        ("failed", 7, 4, "retry"),
        ("partial", 6, 1, None),
        ("partial", 7, 1, "retry"),
        ("no_data", 7, 7, "retry"),
        ("no_data", 29, 8, None),
        ("no_data", 30, 8, "retry"),
        ("unavailable", 999, 1, None),
        ("loaded", 999, 1, None),
    ],
)
def test_when_an_old_quarter_is_due_again(status, days_ago, attempts, expected):
    assert due(status, days_ago, attempts) == expected


def test_only_recent_loaded_quarters_are_rechecked():
    assert due("loaded", 30, period=RECENT) == "recheck"
    assert due("loaded", 29, period=RECENT) is None
    assert due("loaded", 30, period=date(2026, 6, 30)) == "recheck"
    assert due("loaded", 30, period=date(2026, 3, 31)) is None


def test_new_units_come_first_then_retries_oldest_quarter_first():
    states = {
        ("620004", OLD): UnitState("failed", 1, NOW),
        ("620004", RECENT): UnitState("loaded", 1, NOW - timedelta(days=60)),
    }
    units = due_units(CONFIG, states, NOW)
    assert len(units) == len(CONFIG.banks) * 27
    assert [(u.bank_code, u.period) for u in units[:2]] == [("620002", OLD), ("620006", OLD)]
    assert [u.reason for u in units[-2:]] == ["retry", "recheck"]
