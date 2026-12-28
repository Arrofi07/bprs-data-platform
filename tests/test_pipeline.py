"""The parse command end to end in a local folder, and the storage rules."""

import csv
import shutil
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from bprs import cli
from bprs.storage import LocalStorage, S3Storage

FIXTURES = Path(__file__).parent / "fixtures"
UNIT = "period=2023-09-30/bank=620004"


def run_parse(monkeypatch, root, *extra):
    command = ["bprs", "parse", "--bank", "620004", "--period", "2023-09", "--data", str(root)]
    monkeypatch.setattr("sys.argv", [*command, *extra])
    cli.main()


def test_parse_writes_the_silver_table_and_rerun_does_not_duplicate(tmp_path, monkeypatch):
    bronze = tmp_path / "bronze/ojk_bprs" / UNIT
    bronze.mkdir(parents=True)
    for file in FIXTURES.glob("2023-09-30_*.xlsx"):
        shutil.copy(file, bronze / file.name.removeprefix("2023-09-30_"))

    run_parse(monkeypatch, tmp_path)
    run_parse(monkeypatch, tmp_path, "--csv", str(tmp_path / "copy.csv"))

    files = list((tmp_path / "silver/report_line" / UNIT).iterdir())
    assert [f.name for f in files] == ["data.parquet"]
    rows = pq.ParquetFile(files[0]).read().to_pylist()
    assert len({(r["report_code"], r["account_key"], r["metric"]) for r in rows}) == len(rows)
    assert len({r["report_code"] for r in rows}) == 8
    total = next(r for r in rows if r["account_label"] == "Total Aset")
    assert (total["value"], total["unit"]) == (434272440, "ribuan_rupiah")
    assert total["source_file"].endswith("posisi_keuangan.xlsx")
    with (tmp_path / "copy.csv").open(encoding="utf-8", newline="") as file:
        copy = list(csv.DictReader(file))
    assert len(copy) == len(rows) and copy[0]["bank_code"] == "620004"


def test_parse_without_downloads_says_what_to_do(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="run `bprs fetch` first"):
        run_parse(monkeypatch, tmp_path)


def test_storage_paths(tmp_path):
    storage = LocalStorage(str(tmp_path))
    storage.write("a/b.txt", b"x")
    assert storage.read("a/b.txt") == b"x"
    with pytest.raises(ValueError, match="s3://"):
        S3Storage("s3://bucket-without-env")
