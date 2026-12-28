"""Builds gold with dbt when silver has changed (design.md §4.3).

It looks only at the note in DynamoDB, not at how silver was loaded. A failed build is
therefore repeated on the next run, even if nothing new was loaded.
"""

import os

from airflow.providers.standard.hooks.subprocess import SubprocessHook
from airflow.sdk import dag, task

from bprs.pipeline import utc_now
from bprs.state import DynamoState

ENV = os.environ.get("BPRS_ENV", "dev")  # also the name of the dbt target
STATE_TABLE = f"bprs_{ENV}_ingestion_state"
DBT = "/opt/airflow/dbt-env/bin/dbt"
DBT_PROJECT = "/opt/airflow/dbt"


@dag(
    schedule=None,
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    tags=["bprs"],
    doc_md=__doc__,
)
def bprs_transform():
    # An empty answer skips dbt_build, but not the tasks after it.
    @task.short_circuit(ignore_downstream_trigger_rules=False)
    def check_silver() -> str | None:
        version = DynamoState(STATE_TABLE).silver_to_build()
        print(f"Silver to build: {version}" if version else "Gold is up to date")
        return version

    @task
    def dbt_build(version: str) -> None:
        command = [DBT, "build", "--target", ENV, "--threads", "4", "--no-use-colors"]
        result = SubprocessHook().run_command(
            [*command, "--project-dir", DBT_PROJECT, "--profiles-dir", DBT_PROJECT]
        )
        if result.exit_code != 0:
            raise RuntimeError("dbt build failed, see the lines above")
        DynamoState(STATE_TABLE).save_built_from(version)

    @task(trigger_rule="all_done")
    def write_heartbeat() -> None:
        DynamoState(STATE_TABLE).save_heartbeat(utc_now())

    # Airflow judges a run by its last tasks. Without this one, a successful heartbeat
    # would hide a failed build.
    @task(trigger_rule="one_failed")
    def watcher() -> None:
        raise RuntimeError("A task above failed")

    version = check_silver()
    build = dbt_build(version)
    heartbeat = write_heartbeat()
    version >> build >> heartbeat
    [version, build, heartbeat] >> watcher()


bprs_transform()
