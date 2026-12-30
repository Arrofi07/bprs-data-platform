"""Builds gold with dbt, but only when silver, the dbt project or the bank list has changed."""

import hashlib
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

NOT_PART_OF_THE_PROJECT = {"target", "logs", "dbt_packages"}


class BuildNotes(Protocol):
    def silver_to_build(self, dbt_version: str) -> str | None: ...
    def save_built(self, silver_version: str, dbt_version: str) -> None: ...


def dbt_version(project: Path, banks: Iterable[str]) -> str:
    """Changes when any model, test, seed or setting changes, or a bank is added or removed.

    The banks count because Athena sees a new one only after its history is loaded. A build in
    between would note the new files as done without showing them. Same on every computer.
    """
    digest = hashlib.sha256()
    for path in sorted(project.rglob("*")):
        name = path.relative_to(project)
        if (
            path.suffix in (".sql", ".yml", ".csv")
            and name.parts[0] not in NOT_PART_OF_THE_PROJECT
            and not path.name.startswith(".")
        ):
            digest.update(f"{name.as_posix()}\0".encode() + path.read_bytes() + b"\0")
    digest.update(b"banks\0" + ",".join(sorted(banks)).encode())
    return digest.hexdigest()


def run_dbt(target: str, project: Path, dbt: str) -> None:
    """Run all models and tests, showing the output while it runs."""
    command = [dbt, "build", "--target", target, "--threads", "4", "--no-use-colors"]
    command += ["--project-dir", str(project), "--profiles-dir", str(project)]
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    ) as process:
        for line in process.stdout:
            print(line, end="", flush=True)
    if process.returncode != 0:
        raise RuntimeError(f"dbt build failed for {target}, see the lines above")


def build_gold(
    notes: BuildNotes,
    env: str,
    project: Path,
    banks: Iterable[str],
    dbt: str = "dbt",
    run=run_dbt,
) -> bool:
    """Build the test tables, then the live ones. Return False if there was nothing to do.

    Any failure stops here: the live tables stay as they were, and because nothing is noted,
    the next run tries again.
    """
    code = dbt_version(project, banks)
    silver = notes.silver_to_build(code)
    if silver is None:
        print("Gold is up to date")
        return False
    print(f"Building gold from silver {silver}, dbt project {code[:12]}", flush=True)
    for target in ("test", env):
        run(target, project, dbt)
    notes.save_built(silver, code)
    return True
