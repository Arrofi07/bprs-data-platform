"""Download published BPRS reports from the OJK report viewer (design.md §2.1)."""

import re
import time

import requests

BASE_URL = "https://cfs.ojk.go.id/cfs"
USER_AGENT = "Mozilla/5.0 (compatible; report-downloader/0.1)"
CONTROL_ID = re.compile(r"ControlID=([a-f0-9]{32})")

# Report code -> OJK report type within template BPS-901.
REPORT_TYPES = {
    "posisi_keuangan": "000001",
    "laba_rugi": "000002",
    "rasio": "000003",
    "zakat_wakaf": "000004",
    "dana_kebajikan": "000005",
    "bagi_hasil": "000006",
    "kualitas_aset": "000007",
    "info_lainnya": "000008",
    "kontinjensi": "000009",
}


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session


def fetch_report(
    session: requests.Session,
    bank_code: str,
    bank_name: str,
    year: int,
    month: int,
    report: str,
    delay_seconds: float = 1.0,
    timeout_seconds: float = 60,
) -> bytes | None:
    """Return the report as .xlsx bytes, or None if OJK has no such report."""
    # Request 1: OJK renders the report and puts its ControlID in the page.
    page = session.get(
        f"{BASE_URL}/ReportViewerForm.aspx",
        params={
            "BankCodeNumber": bank_code,
            "BankCode": bank_name,
            "Month": f"{month:02d}",
            "Year": year,
            "FinancialReportPeriodTypeCode": "R",
            "FinancialReportTypeCode": f"BPS-901-{REPORT_TYPES[report]}",
        },
        timeout=timeout_seconds,
    )
    page.raise_for_status()
    time.sleep(delay_seconds)
    match = CONTROL_ID.search(page.text)
    if match is None:
        return None

    # Request 2: export the rendered report as Excel.
    export = session.get(
        f"{BASE_URL}/Reserved.ReportViewerWebControl.axd",
        params={
            "Culture": "1033",
            "CultureOverrides": "True",
            "UICulture": "1033",
            "UICultureOverrides": "True",
            "ReportStack": "1",
            "ControlID": match.group(1),
            "Mode": "true",
            "OpType": "Export",
            "FileName": "Report",
            "ContentDisposition": "OnlyHtmlInline",
            "Format": "EXCELOPENXML",
        },
        timeout=timeout_seconds,
    )
    export.raise_for_status()
    time.sleep(delay_seconds)
    if not export.content.startswith(b"PK"):  # .xlsx files are zip archives
        raise ValueError(f"{report}: OJK did not return an .xlsx file")
    return export.content
