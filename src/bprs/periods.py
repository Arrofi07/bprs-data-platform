"""Quarters, always written as the last day of the quarter."""

import calendar
from datetime import date


def quarter_end(text: str) -> date:
    """ "2023-09" -> 2023-09-30. Raises ValueError if it is not the end of a quarter."""
    year, month = (int(part) for part in text.split("-"))
    if month not in (3, 6, 9, 12):
        raise ValueError(f"{text}: BPRS report quarterly, use month 03, 06, 09 or 12")
    return date(year, month, calendar.monthrange(year, month)[1])


def next_quarter(period: date) -> date:
    year, month = (period.year, period.month + 3) if period.month < 12 else (period.year + 1, 3)
    return date(year, month, calendar.monthrange(year, month)[1])
