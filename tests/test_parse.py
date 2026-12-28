"""Parser tests on real OJK files from before and after the Dec 2024 unit change."""

from datetime import date
from pathlib import Path

import pytest

from bprs.parse import parse_report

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
