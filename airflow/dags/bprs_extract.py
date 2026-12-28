"""Loads every bank-quarter that is due, from OJK to silver (design.md §4.3).

Does the same as `bprs run`, with one task per bank-quarter. Do not run both at the same
time. It has to run where OJK answers, which is not on AWS.
"""

import os
from datetime import date

from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import dag, get_current_context, task
from airflow.sdk.exceptions import AirflowSkipException

from bprs.config import load_config
from bprs.pipeline import MAX_FAILURES_IN_A_ROW, OjkSource, run_unit, utc_now
from bprs.planner import Unit, due_units
from bprs.state import DynamoState
from bprs.storage import open_storage

ENV = os.environ.get("BPRS_ENV", "dev")
STATE_TABLE = f"bprs_{ENV}_ingestion_state"
CONFIG = "/opt/bprs/pipeline.yml"


def ojk_seems_down() -> bool:
    """True if the bank-quarters just before this one all failed (or were not tried)."""
    ti = get_current_context()["ti"]
    if ti.map_index < MAX_FAILURES_IN_A_ROW:
        return False
    states = ti.get_task_states(dag_id=ti.dag_id, task_ids=[ti.task_id], run_ids=[ti.run_id])
    before = range(ti.map_index - MAX_FAILURES_IN_A_ROW, ti.map_index)
    return all(
        states[ti.run_id].get(f"{ti.task_id}_{index}") in ("failed", "skipped") for index in before
    )


@dag(
    schedule=None,
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    tags=["bprs"],
    doc_md=__doc__,
)
def bprs_extract():
    @task
    def plan() -> list[dict[str, str]]:
        config = load_config(CONFIG)
        states = DynamoState(STATE_TABLE).load(list(config.banks))
        units = due_units(config, states, utc_now())
        print(f"{len(units)} due, this run takes at most {config.max_units_per_run}")
        return [
            {"bank": unit.bank_code, "period": unit.period.isoformat(), "reason": unit.reason}
            for unit in units[: config.max_units_per_run]
        ]

    # One at a time, to be polite to OJK. No Airflow retries: the downloader tries each
    # report several times, and the next run picks up what failed.
    @task(max_active_tis_per_dag=1, retries=0, map_index_template="{{ unit_name }}")
    def load_unit(unit: dict[str, str]) -> None:
        bank, period = unit["bank"], date.fromisoformat(unit["period"])
        get_current_context()["unit_name"] = f"{bank} {period}"
        if ojk_seems_down():
            raise AirflowSkipException("Not tried: OJK seems to be down. Still due next time")

        config = load_config(CONFIG)
        state_store = DynamoState(STATE_TABLE)
        state, error = run_unit(
            Unit(bank, period, unit["reason"]),
            state_store.load([bank]).get((bank, period)),
            open_storage(f"s3://{os.environ['BPRS_BUCKET']}/{ENV}"),
            state_store,
            OjkSource(config.banks, config.http),
        )
        print(f"{state.status}, {state.rows_loaded} rows {state.reason}")
        if error:
            raise error

    # Also after failures: what was loaded before them should reach the dashboard.
    start_transform = TriggerDagRunOperator(
        task_id="start_transform", trigger_dag_id="bprs_transform", trigger_rule="all_done"
    )

    # Marks the run as failed if any task failed, see bprs_transform.
    @task(trigger_rule="one_failed")
    def watcher() -> None:
        raise RuntimeError("A task above failed")

    units = plan()
    loaded = load_unit.expand(unit=units)
    loaded >> start_transform
    [units, loaded, start_transform] >> watcher()


bprs_extract()
