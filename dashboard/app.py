"""BPRS dashboard: key figures per bank and quarter, read from the gold table in Athena.

Run it from the project folder with:
AWS_PROFILE=bprs uv run streamlit run dashboard/app.py
"""

import time

import boto3
import pandas as pd
import streamlit as st

REGION = "eu-north-1"
WORKGROUP = "bprs_dev_dashboard"
QUERY = "SELECT * FROM bprs_dev_gold.fct_bank_quarter_metrics ORDER BY bank_name, period"
QUERY_TIMEOUT_SECONDS = 60

# column -> (label, explanation)
AMOUNTS = {
    "total_aset_rupiah": ("Total assets", "Total Aset"),
    "dana_pihak_ketiga_rupiah": (
        "Customer deposits",
        "Dana Pihak Ketiga: savings, time deposits and profit-sharing funds, "
        "added up from the balance sheet",
    ),
    "pembiayaan_rupiah": (
        "Financing",
        "Pembiayaan: receivables, profit-sharing and lease financing before provisions, "
        "added up from the balance sheet",
    ),
    "laba_bersih_rupiah": (
        "Net profit",
        "Laba Bersih as published. It probably counts from January to the end of the "
        "quarter, so do not compare different quarters.",
    ),
}
RATIOS = {
    "kpmm_persen": ("KPMM", "Capital adequacy: capital compared with risk-weighted assets"),
    "npf_net_persen": ("NPF net", "Problem financing after provisions, share of all financing"),
    "npf_gross_persen": ("NPF gross", "Problem financing before provisions"),
    "roa_persen": ("ROA", "Return on assets"),
    "bopo_persen": ("BOPO", "Operating costs compared with operating income; lower is better"),
    "fdr_persen": ("FDR", "Financing compared with deposits, as published by OJK"),
    "cash_ratio_persen": ("Cash ratio", "Liquid assets compared with short-term liabilities"),
}


@st.cache_data(ttl=3600, show_spinner="Loading data…")
def load_metrics() -> pd.DataFrame:
    athena = boto3.client("athena", region_name=REGION)
    query_id = athena.start_query_execution(QueryString=QUERY, WorkGroup=WORKGROUP)[
        "QueryExecutionId"
    ]
    deadline = time.monotonic() + QUERY_TIMEOUT_SECONDS
    while True:
        status = athena.get_query_execution(QueryExecutionId=query_id)["QueryExecution"]["Status"]
        if status["State"] == "SUCCEEDED":
            break
        if status["State"] in ("FAILED", "CANCELLED"):
            raise RuntimeError(f"Athena query failed: {status.get('StateChangeReason')}")
        if time.monotonic() > deadline:
            raise TimeoutError("Athena did not answer in time")
        time.sleep(0.5)

    rows = []
    for page in athena.get_paginator("get_query_results").paginate(QueryExecutionId=query_id):
        for row in page["ResultSet"]["Rows"]:
            rows.append([cell.get("VarCharValue") for cell in row["Data"]])
    data = pd.DataFrame(rows[1:], columns=rows[0])  # the first row holds the column names
    numbers = [*AMOUNTS, *RATIOS]
    data[numbers] = data[numbers].apply(pd.to_numeric)
    return data


def rupiah(value: float) -> str:
    return "Not published" if pd.isna(value) else f"Rp {value / 1e9:,.1f} bn"


def percent(value: float) -> str:
    return "Not published" if pd.isna(value) else f"{value:.2f}%"


def cards(row: pd.Series, metrics: dict, show, per_row: int = 4) -> None:
    items = list(metrics.items())
    for start in range(0, len(items), per_row):
        columns = st.columns(per_row)
        for column, (name, (label, explanation)) in zip(columns, items[start:], strict=False):
            column.metric(label, show(row[name]), help=explanation, border=True)


st.set_page_config(page_title="BPRS dashboard", page_icon="🏦", layout="wide")
st.title("Indonesian Islamic rural banks (BPRS)")

try:
    data = load_metrics()
except Exception as error:  # show a readable message instead of a stack trace
    print(f"Loading failed: {error!r}")
    st.error("The data could not be loaded. Please try again later.")
    st.stop()
if data.empty:
    st.info("There is no data yet.")
    st.stop()

bank_filter, quarter_filter, _ = st.columns([3, 1, 2])
bank = bank_filter.selectbox("Bank", data["bank_name"].unique())
history = data[data["bank_name"] == bank].sort_values("period", ascending=False)
quarter = quarter_filter.selectbox("Quarter", history["quarter"])
selected = history[history["quarter"] == quarter].iloc[0]

period_end = pd.Timestamp(selected["period"])
st.subheader(f"{quarter}: figures as of {period_end.day} {period_end:%B %Y}")
cards(selected, AMOUNTS, rupiah)
cards(selected, RATIOS, percent)

st.subheader("All available quarters")
table = pd.DataFrame({"Quarter": history["quarter"]})
for name, (label, _) in AMOUNTS.items():
    table[label] = history[name].map(rupiah)
for name, (label, _) in RATIOS.items():
    table[label] = history[name].map(percent)
st.dataframe(table, hide_index=True)

st.caption(
    "Source: quarterly reports published by OJK (cfs.ojk.go.id), marked 'unaudited by OJK'. "
    "bn = billion rupiah. Deposits and financing are our own sums of published accounts. "
    "This is an independent project, not affiliated with OJK or the banks."
)
