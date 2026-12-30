"""Builds gold with dbt when silver, dbt or the bank list has changed (design.md §4.3).

GitHub Actions does this every day with `bprs transform`, which uses the same code. Start
this workflow only by hand, and not while the GitHub job is running.
"""

import os
from pathlib import Path

from airflow.sdk import dag, task

from bprs.config import load_config
from bprs.pipeline import utc_now
from bprs.state import DynamoState
from bprs.transform import build_gold

ENV = os.environ.get("BPRS_ENV", "dev")
STATE_TABLE = f"bprs_{ENV}_ingestion_state"
DBT = "/opt/airflow/dbt-env/bin/dbt"
DBT_PROJECT = Path("/opt/airflow/dbt")
CONFIG = "/opt/bprs/pipeline.yml"


@dag(
    schedule=None,
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    tags=["bprs"],
    doc_md=__doc__,
)
def bprs_transform():
    @task
    def dbt_build() -> None:
        banks = load_config(CONFIG).banks
        build_gold(DynamoState(STATE_TABLE), ENV, DBT_PROJECT, banks, DBT)

    @task(trigger_rule="all_done")
    def write_heartbeat() -> None:
        DynamoState(STATE_TABLE).save_heartbeat(utc_now())

    # Airflow judges a run by its last tasks. Without this one, a successful heartbeat
    # would hide a failed build.
    @task(trigger_rule="one_failed")
    def watcher() -> None:
        raise RuntimeError("A task above failed")

    build, heartbeat = dbt_build(), write_heartbeat()
    build >> heartbeat
    [build, heartbeat] >> watcher()


bprs_transform()
