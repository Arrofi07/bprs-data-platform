"""Decides which bank-quarters to work on next (design.md §4.2).

The plan depends only on what is already recorded, never on when the last run was. A
failed or missed day therefore skips nothing.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from bprs.config import Config
from bprs.periods import next_quarter
from bprs.state import UnitState


@dataclass(frozen=True)
class Unit:
    """The unit of work: one bank and one quarter."""

    bank_code: str
    period: date
    reason: str  # "new", "retry" or "recheck"


ORDER = {"new": 0, "retry": 1, "recheck": 2}


def eligible_periods(config: Config, today: date) -> list[date]:
    """Quarters from the start until the latest one OJK should have published."""
    periods = []
    period = config.start_period
    while period + timedelta(days=config.publication_lag_days) <= today:
        periods.append(period)
        period = next_quarter(period)
    return periods


def due_units(
    config: Config, states: dict[tuple[str, date], UnitState], now: datetime
) -> list[Unit]:
    """Everything that is due: new units first, then retries, then rechecks; oldest first."""
    periods = eligible_periods(config, now.date())
    recent = set(periods[-config.recheck_quarters :])
    units = []
    for bank_order, bank in enumerate(config.banks):
        for period in periods:
            reason = _reason(config, states.get((bank, period)), period in recent, now)
            if reason:
                units.append((ORDER[reason], period, bank_order, Unit(bank, period, reason)))
    return [unit for *_, unit in sorted(units, key=lambda item: item[:3])]


def _reason(config: Config, state: UnitState | None, is_recent: bool, now: datetime) -> str | None:
    if state is None:
        return "new"

    weekly, monthly = config.retry_after_days, config.slow_retry_days
    match state.status:
        case "failed":
            wait = 0 if state.attempts < config.failed_attempts_before_slowdown else weekly
        case "partial":
            wait = weekly
        case "no_data":
            wait = weekly if state.attempts < config.no_data_weekly_attempts else monthly
        case "loaded" if is_recent:
            wait = monthly
        case _:  # an older loaded quarter, or "unavailable"
            return None
    if now - state.last_attempt_at < timedelta(days=wait):
        return None
    return "recheck" if state.status == "loaded" else "retry"
