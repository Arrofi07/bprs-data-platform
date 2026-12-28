"""Says which reports should be loaded. The daily job turns this into a GitHub issue."""

from datetime import date, datetime, timedelta

from bprs.config import Config
from bprs.planner import Unit, due_units
from bprs.state import UnitState

HEADINGS = {
    "new": "New quarter",
    "retry": "Was missing or incomplete, try again",
    "recheck": "Recent quarter, check for corrections",
}
HOW_TO = """\
**To load them**, start Docker on the laptop and run in the project folder:
```
aws login --profile bprs
docker compose up -d
```
Then open http://localhost:8080 and trigger `bprs_extract`. This issue closes by itself after
the next daily job."""


def units_to_mention(
    config: Config, states: dict[tuple[str, date], UnitState], now: datetime
) -> list[Unit]:
    """New quarters at once; retries and rechecks only after waiting for some days."""
    earlier = now - timedelta(days=config.reminder_after_days)
    waiting = {(u.bank_code, u.period) for u in due_units(config, states, earlier)}
    return [
        unit
        for unit in due_units(config, states, now)
        if unit.reason == "new" or (unit.bank_code, unit.period) in waiting
    ]


def reminder_text(config: Config, units: list[Unit]) -> str:
    """Markdown for the issue. Empty if there is nothing to load."""
    if not units:
        return ""
    lines = ["These reports can be loaded from OJK now.", ""]
    for reason, heading in HEADINGS.items():
        items = [unit for unit in units if unit.reason == reason]
        if items:
            lines.append(f"**{heading}**")
            for unit in items:
                quarter = f"{unit.period.year}-Q{unit.period.month // 3}"
                bank = config.banks[unit.bank_code].rsplit("Syariah ", 1)[-1]
                lines.append(f"- {bank}: {quarter}")
            lines.append("")
    return "\n".join([*lines, HOW_TO])
