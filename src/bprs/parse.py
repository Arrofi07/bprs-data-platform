"""Turn an OJK report (.xlsx) into plain rows (design.md §5.2)."""

import re
from dataclasses import dataclass
from datetime import date
from io import BytesIO

from openpyxl import load_workbook

MONTHS = {"Maret": (3, 31), "Juni": (6, 30), "September": (9, 30), "Desember": (12, 31)}
UNITS = {"Ribuan Rp.": "ribuan_rupiah", "Satuan Rp.": "rupiah"}

# Report code -> (header of the label column, header of the value column)
COLUMNS = {
    "posisi_keuangan": ("Pos", "Posisi Tanggal Laporan"),
    "laba_rugi": ("Pos", "Posisi Tanggal Laporan"),
    "rasio": ("Jenis Rasio", "Nilai Rasio (%)"),
}


@dataclass(frozen=True)
class ReportLine:
    bank_code: str
    period: date
    report_code: str
    line_no: int
    account_label: str
    metric: str
    value: float
    unit: str
    bank_name_in_report: str


def parse_report(content: bytes, report: str, bank_code: str, period: date) -> list[ReportLine]:
    """Return one row per line that has a value; values are exactly as reported.

    Raises ValueError if the file is not the requested bank and quarter, or if its
    layout is not the one we know.
    """
    label_header, value_header = COLUMNS[report]
    sheet = load_workbook(BytesIO(content), data_only=True).active
    rows = [
        [c.strip() if isinstance(c, str) else c for c in row]
        for row in sheet.iter_rows(values_only=True)
    ]

    header_at = next(
        (i for i, r in enumerate(rows) if label_header in r and value_header in r), None
    )
    if header_at is None:
        raise ValueError(f"{report}: no header row with {label_header!r} and {value_header!r}")
    # Read values by column position, never as "the first number in the row":
    # the next column holds last year's figures.
    label_col = rows[header_at].index(label_header)
    value_col = rows[header_at].index(value_header)

    preamble = [c for row in rows[:header_at] for c in row if isinstance(c, str) and c]
    bank_name = _check_bank(preamble, report, bank_code)
    _check_period(preamble, report, period)
    unit = "persen" if report == "rasio" else _find_unit(preamble, report)

    lines = []
    for line_no, row in enumerate(rows[header_at + 1 :], start=1):
        if any(isinstance(c, str) and re.fullmatch(r"\d+\.", c) for c in row):
            break  # numbered footnotes start here
        label, value = row[label_col], row[value_col]
        if not label or value in (None, ""):
            continue  # blank row, or a heading such as "5. Piutang"
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError(f"{report}: {label!r} has a non-numeric value {value!r}")
        lines.append(
            ReportLine(
                bank_code, period, report, line_no, label, "nilai", float(value), unit, bank_name
            )
        )
    return lines


def _check_bank(preamble: list[str], report: str, bank_code: str) -> str:
    for text in preamble:
        if match := re.fullmatch(r"(\d{6}) - (.+)", text):
            if match[1] != bank_code:
                raise ValueError(f"{report}: asked for bank {bank_code}, file is for {match[1]}")
            return match[2]
    raise ValueError(f"{report}: no bank name in the report header")


def _check_period(preamble: list[str], report: str, period: date) -> None:
    for text in preamble:
        match = re.fullmatch(r"(\w+) (\d{4})", text)
        if match and match[1] in MONTHS:
            found = date(int(match[2]), *MONTHS[match[1]])
            if found != period:
                raise ValueError(f"{report}: asked for {period}, file is for {found}")
            return
    raise ValueError(f"{report}: no period in the report header")


def _find_unit(preamble: list[str], report: str) -> str:
    for text in preamble:
        if text in UNITS:
            return UNITS[text]
    raise ValueError(f"{report}: no known unit in the report header")
