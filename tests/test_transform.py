"""The order of the dbt builds, without running dbt."""

import pytest

from bprs.transform import build_gold, dbt_version

BANKS = ["620004", "620002"]


class Notes:
    def __init__(self, silver="B"):
        self.silver, self.saved = silver, None

    def silver_to_build(self, dbt_version):
        return self.silver

    def save_built(self, *versions):
        self.saved = versions


def build(tmp_path, notes, broken=None):
    targets = []

    def run(target, project, dbt):
        targets.append(target)
        if target == broken:
            raise RuntimeError("a dbt test failed")

    try:
        build_gold(notes, "dev", tmp_path, BANKS, run=run)
    finally:
        notes.targets = targets


def test_builds_the_test_tables_before_the_live_ones(tmp_path):
    notes = Notes()
    build(tmp_path, notes)
    assert notes.targets == ["test", "dev"]
    assert notes.saved == ("B", dbt_version(tmp_path, BANKS))


def test_a_failed_test_build_never_reaches_the_live_tables(tmp_path):
    notes = Notes()
    with pytest.raises(RuntimeError):
        build(tmp_path, notes, broken="test")
    assert notes.targets == ["test"] and notes.saved is None


def test_nothing_to_do(tmp_path):
    notes = Notes(silver=None)
    build(tmp_path, notes)
    assert notes.targets == [] and notes.saved is None


def test_dbt_version_follows_the_project_but_not_its_output(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a.sql").write_text("select 1")
    before = dbt_version(tmp_path, BANKS)
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "a.sql").write_text("compiled")
    (tmp_path / ".user.yml").write_text("id: 1")
    assert dbt_version(tmp_path, BANKS) == before
    (tmp_path / "models" / "a.sql").write_text("select 2")
    assert dbt_version(tmp_path, BANKS) != before


def test_a_new_bank_starts_a_build_but_its_place_in_the_list_does_not(tmp_path):
    before = dbt_version(tmp_path, BANKS)
    assert dbt_version(tmp_path, [*BANKS, "620026"]) != before
    assert dbt_version(tmp_path, reversed(BANKS)) == before
