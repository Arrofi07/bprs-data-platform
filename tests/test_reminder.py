from datetime import date, datetime, timedelta

import pytest

from bprs.config import load_config
from bprs.planner import Unit, eligible_periods
from bprs.reminder import reminder_text, units_to_mention
from bprs.state import UnitState

CONFIG = load_config()
NOW = datetime(2026, 12, 28, 12)
RECENT = date(2026, 9, 30)


def mentioned(state, now=NOW):
    """The units in the reminder if everything is fine except one bank-quarter."""
    states = {
        (bank, p): UnitState("unavailable", 1, NOW)
        for bank in CONFIG.banks
        for p in eligible_periods(CONFIG, NOW.date())
    }
    states["620006", RECENT] = state
    return units_to_mention(CONFIG, states, now)


@pytest.mark.parametrize(
    ("status", "days_ago", "expected"),
    [
        ("no_data", 13, []),  # due for 6 days
        ("no_data", 14, ["retry"]),
        ("failed", 6, []),
        ("failed", 7, ["retry"]),
        ("loaded", 36, []),
        ("loaded", 37, ["recheck"]),
    ],
)
def test_old_work_is_mentioned_after_seven_days(status, days_ago, expected):
    units = mentioned(UnitState(status, 1, NOW - timedelta(days=days_ago)))
    assert [unit.reason for unit in units] == expected


def test_a_new_quarter_is_mentioned_at_once():
    fine = UnitState("unavailable", 1, NOW)
    assert mentioned(fine, datetime(2027, 2, 28, 23)) == []
    units = mentioned(fine, datetime(2027, 3, 1, 1))
    assert {(u.reason, u.period) for u in units} == {("new", date(2026, 12, 31))}
    assert [u.bank_code for u in units] == list(CONFIG.banks)


def test_text():
    assert reminder_text(CONFIG, []) == ""
    text = reminder_text(CONFIG, [Unit("620006", RECENT, "retry")])
    assert "try again**\n- Hasanah Mandiri: 2026-Q3\n" in text and "New quarter" not in text


def test_only_the_first_syariah_is_cut_from_the_name():
    text = reminder_text(CONFIG, [Unit("620137", RECENT, "new")])
    assert "- Central Syariah Utama: 2026-Q3\n" in text
