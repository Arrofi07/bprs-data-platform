"""Settings from config/pipeline.yml."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from bprs.periods import quarter_end


@dataclass(frozen=True)
class Http:
    request_delay_seconds: float
    timeout_seconds: float
    retries: int


@dataclass(frozen=True)
class Config:
    start_period: date
    publication_lag_days: int
    max_units_per_run: int
    failed_attempts_before_slowdown: int
    retry_after_days: int
    no_data_weekly_attempts: int
    slow_retry_days: int
    recheck_quarters: int
    reminder_after_days: int
    http: Http
    banks: dict[str, str]  # code -> name


def load_config(path: str = "config/pipeline.yml") -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    raw["start_period"] = quarter_end(raw["start_period"])
    raw["http"] = Http(**raw["http"])
    raw["banks"] = {bank["code"]: bank["name"] for bank in raw["banks"]}
    return Config(**raw)
