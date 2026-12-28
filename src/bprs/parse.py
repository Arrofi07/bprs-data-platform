"""Turn an OJK report (.xlsx) into plain rows (design.md §5.2)."""

import re
from dataclasses import dataclass
from datetime import date
from io import BytesIO

from openpyxl import load_workbook

MONTHS = {"Maret": (3, 31), "Juni": (6, 30), "September": (9, 30), "Desember": (12, 31)}
UNITS = {"Ribuan Rp.": "ribuan_rupiah", "Satuan Rp.": "rupiah"}

PERCENT_METRICS = {"nisbah", "indikasi_rate_of_return"}


@dataclass(frozen=True)
class Layout:
    label: str  # header of the column with the account names
    values: dict[str, str]  # header of each value column -> metric name
    sections_in_key: bool = False  # put headings such as "ASET" in the account key


AMOUNT = {"Posisi Tanggal Laporan": "nilai"}

# info_lainnya is text (directors, shareholders) and stays in bronze only.
LAYOUTS = {
    "posisi_keuangan": Layout("Pos", AMOUNT),
    "laba_rugi": Layout("Pos", AMOUNT),
    "kontinjensi": Layout("Pos", AMOUNT),
    "rasio": Layout("Jenis Rasio", {"Nilai Rasio (%)": "nilai"}),
    "zakat_wakaf": Layout("Uraian", AMOUNT),
    "dana_kebajikan": Layout("Uraian", AMOUNT),
    "bagi_hasil": Layout(
        "Jenis Penghimpunan/Penyaluran Dana",
        {
            "Saldo Rata - Rata": "saldo_rata_rata",
            "Pendapatan yang Akan Dibagihasilkan/yang akan Diterima": "pendapatan",
            "Nisbah": "nisbah",
            "Jumlah Bagi Hasil": "jumlah_bagi_hasil",
            "Indikasi Rate of Return": "indikasi_rate_of_return",
        },
        sections_in_key=True,
    ),
    "kualitas_aset": Layout(
        "Aset",
        {
            "L": "lancar",
            "DPK": "dalam_perhatian_khusus",
            "KL": "kurang_lancar",
            "D": "diragukan",
            "M": "macet",
            "Jumlah": "jumlah",
        },
    ),
}


# Without these a bank-quarter is not usable (design.md §2.2).
CORE_REPORTS = {"posisi_keuangan", "laba_rugi", "rasio", "kualitas_aset"}


@dataclass(frozen=True)
class ReportLine:
    bank_code: str
    period: date
    report_code: str
    line_no: int
    account_label: str
    account_key: str
    metric: str
    value: float
    unit: str
    bank_name_in_report: str


def parse_report(content: bytes, report: str, bank_code: str, period: date) -> list[ReportLine]:
    """Return one row per value; values are exactly as reported.

    Raises ValueError if the file is not the requested bank and quarter, or if its
    layout is not the one we know.
    """
    layout = LAYOUTS[report]
    sheet = load_workbook(BytesIO(content), data_only=True).active
    rows = [
        [" ".join(c.split()) if isinstance(c, str) else c for c in row]
        for row in sheet.iter_rows(values_only=True)
    ]

    # The value headers are in one row; the label header is in that row or just above it.
    header_at = next(
        (i for i, r in enumerate(rows) if all(header in r for header in layout.values)), None
    )
    label_col = None
    if header_at is not None:
        above = rows[max(header_at - 1, 0) : header_at + 1]
        label_col = next((r.index(layout.label) for r in above if layout.label in r), None)
    if label_col is None:
        raise ValueError(f"{report}: the column headers are not the ones we know")
    # Read values by column position, never as "the first number in the row":
    # some cells are empty, and the next column can hold last year's figures.
    columns = {metric: rows[header_at].index(header) for header, metric in layout.values.items()}

    preamble = [c for row in rows[:header_at] for c in row if isinstance(c, str) and c]
    bank_name = _check_bank(preamble, report, bank_code)
    _check_period(preamble, report, period)
    amount_unit = "persen" if report == "rasio" else _find_unit(preamble, report)

    lines = []
    keys = AccountKeys(layout.sections_in_key)
    for line_no, row in enumerate(rows[header_at + 1 :], start=1):
        if any(isinstance(c, str) and re.fullmatch(r"\d+\.", c) for c in row):
            break  # numbered footnotes start here
        label = row[label_col]
        if not label:
            continue
        values = {m: row[col] for m, col in columns.items() if row[col] not in (None, "")}
        key = keys.next(label, is_heading=not values)
        for metric, value in values.items():
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ValueError(f"{report}: {label!r} has a non-numeric value {value!r}")
            unit = "persen" if metric in PERCENT_METRICS else amount_unit
            lines.append(
                ReportLine(
                    bank_code=bank_code,
                    period=period,
                    report_code=report,
                    line_no=line_no,
                    account_label=label,
                    account_key=key,
                    metric=metric,
                    value=float(value),
                    unit=unit,
                    bank_name_in_report=bank_name,
                )
            )
    return lines


class AccountKeys:
    """Builds a key from the headings above a line, e.g. "piutang::piutang murabahah".

    The same name can appear several times in a report ("Lainnya", "Total Penerimaan");
    the headings tell them apart. Numbers are left out, because OJK renumbers lines.
    """

    # Numbering styles from the highest level to the lowest: "IV." > "1." > "a." > "ii."
    STYLES = (
        (0, re.compile(r"[IVX]+\.? (?=\S)")),
        (1, re.compile(r"\d+\. ?")),
        (3, re.compile(r"(?:i|ii|iii|iv)\.? ")),
        (2, re.compile(r"[a-z]\. ?")),
    )

    def __init__(self, sections_in_key: bool) -> None:
        self.sections_in_key = sections_in_key
        self.path: dict[int, str] = {}  # level -> name of the current heading

    def next(self, label: str, is_heading: bool) -> str:
        for level, style in self.STYLES:
            if match := style.match(label):
                return self._place(level, label[match.end() :])
        if label.lower().startswith(("total", "jumlah")):  # subtotal: belongs to its section
            return "::".join([*filter(None, [self.path.get(0)]), label.lower()])
        if is_heading and label.isupper():
            self.path = {0: label.lower()} if self.sections_in_key else {}
            return label.lower()
        return self._place(1, label)

    def _place(self, level: int, name: str) -> str:
        self.path = {lv: n for lv, n in self.path.items() if lv < level}
        self.path[level] = name.lower().rstrip(":* ")
        return "::".join(self.path[lv] for lv in sorted(self.path))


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
