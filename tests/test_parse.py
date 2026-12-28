"""Parser tests on real OJK files from before and after the Dec 2024 unit change."""

from datetime import date
from pathlib import Path

import pytest

from bprs.parse import LAYOUTS, parse_report

BEFORE, AFTER = date(2023, 9, 30), date(2024, 12, 31)


def load(period, report, bank="620004", ask=None):
    content = (Path(__file__).parent / "fixtures" / f"{period}_{report}.xlsx").read_bytes()
    return parse_report(content, report, bank, ask or period)


def values(period, report):
    return {line.account_label: line.value for line in load(period, report)}


@pytest.mark.parametrize(
    ("period", "total_label", "total", "unit"),
    [
        (BEFORE, "Total Liabilitas dan Ekuitas", 434272440, "ribuan_rupiah"),
        (AFTER, "Total Liabilitas, Dana Syirkah Temporer dan Ekuitas", 530816012390, "rupiah"),
    ],
)
def test_balance_sheet_balances(period, total_label, total, unit):
    found = values(period, "posisi_keuangan")
    assert found["Total Aset"] == found[total_label] == total
    assert {line.unit for line in load(period, "posisi_keuangan")} == {unit}


def test_reads_this_year_not_last_year():
    assert values(BEFORE, "laba_rugi")["XI. Laba Rugi Bersih"] == 7566197


def test_ratios_are_complete_and_without_footnotes():
    lines = load(BEFORE, "rasio")
    assert [line.value for line in lines] == [20.78, 97.72, 100, 1.5, 2.98, 74.49, 72.78, 19.65]
    assert {line.unit for line in lines} == {"persen"}
    assert len(load(AFTER, "rasio")) == 9


def test_headings_are_skipped_and_zeros_are_kept():
    found = values(BEFORE, "posisi_keuangan")
    assert "ASET" not in found and "5. Piutang" not in found
    assert found["2. Kas dalam Valuta Asing"] == 0


def test_wrong_bank_or_quarter_is_rejected():
    with pytest.raises(ValueError, match="file is for 620004"):
        load(BEFORE, "rasio", bank="620002")
    with pytest.raises(ValueError, match="file is for 2023-09-30"):
        load(BEFORE, "rasio", ask=AFTER)


def by_key(period, report):
    return {(line.account_key, line.metric): line.value for line in load(period, report)}


@pytest.mark.parametrize("report", LAYOUTS)
@pytest.mark.parametrize("period", [BEFORE, AFTER])
def test_every_report_has_unique_keys(period, report):
    lines = load(period, report)
    assert lines
    assert len(by_key(period, report)) == len(lines)


@pytest.mark.parametrize("period", [BEFORE, AFTER])
def test_quality_classes_add_up(period):
    found = by_key(period, "kualitas_aset")
    classes = LAYOUTS["kualitas_aset"].values.values()
    for account in {key for key, _ in found}:
        parts = [found.get((account, name), 0) for name in classes if name != "jumlah"]
        assert sum(parts) == found[account, "jumlah"], account


def test_empty_cells_do_not_shift_the_columns():
    found = by_key(BEFORE, "kualitas_aset")
    account = "penempatan pada bank syariah lain"  # has no value for DPK and D
    assert (account, "dalam_perhatian_khusus") not in found
    assert found[account, "jumlah"] == 109134072


def test_profit_sharing_units():
    lines = load(BEFORE, "bagi_hasil")
    units = {line.metric: line.unit for line in lines}
    assert units["nisbah"] == units["indikasi_rate_of_return"] == "persen"
    assert units["saldo_rata_rata"] == "ribuan_rupiah"


def test_keys_keep_repeated_names_apart():
    found = by_key(BEFORE, "zakat_wakaf")
    assert found["sumber dan penyaluran dana zakat::total penerimaan", "nilai"] == 2128276
    assert found["sumber dan penyaluran dana wakaf::total penerimaan", "nilai"] == 0
    assert ("saldo laba::cadangan umum", "nilai") in by_key(BEFORE, "posisi_keuangan")
