"""BPRS dashboard: key figures per bank and quarter, read from the gold table in Athena.

Run it from the project folder with:
AWS_PROFILE=bprs uv run streamlit run dashboard/app.py
"""

import os
import time

import altair as alt
import boto3
import pandas as pd
import streamlit as st

REGION = "eu-north-1"
WORKGROUP = "bprs_dev_dashboard"
# Set BPRS_GOLD_DATABASE=bprs_test_gold to preview the output of `dbt build --target test`.
DATABASE = os.environ.get("BPRS_GOLD_DATABASE", "bprs_dev_gold")
QUERY = f"SELECT * FROM {DATABASE}.fct_bank_quarter_metrics ORDER BY bank_name, period"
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
    "laba_bersih_kuartal_rupiah": (
        "Net profit, this quarter",
        "Our calculation: the published profit counts from January, so we subtract the "
        "quarter before. Needs that quarter to be loaded.",
    ),
    "laba_bersih_rupiah": (
        "Net profit since January",
        "Laba Bersih as published: January to the end of the quarter",
    ),
}
GROWTH = {
    "total_aset_rupiah": "total_aset_qoq_persen",
    "dana_pihak_ketiga_rupiah": "dana_pihak_ketiga_qoq_persen",
    "pembiayaan_rupiah": "pembiayaan_qoq_persen",
}
RATIOS = {
    "kpmm_persen": ("KPMM", "Capital adequacy: capital compared with risk-weighted assets"),
    "npf_net_persen": ("NPF net", "Problem financing after provisions, share of all financing"),
    "npf_gross_persen": ("NPF gross, published", "Problem financing before provisions"),
    "npf_gross_hitung_persen": (
        "NPF gross, our calculation",
        "Substandard, doubtful and loss financing from the asset quality report, "
        "divided by all financing",
    ),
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
    numbers = [*AMOUNTS, *GROWTH.values(), *RATIOS]
    data[numbers] = data[numbers].apply(pd.to_numeric)
    data["rasio_meragukan"] = data["rasio_meragukan"] == "true"
    return data


def rupiah(value: float) -> str:
    if pd.isna(value):
        return "Not available"
    return f"{'-' if value < 0 else ''}Rp {abs(value) / 1e9:,.1f} bn"


def percent(value: float) -> str:
    return "Not published" if pd.isna(value) else f"{value:.2f}%"


def cards(row: pd.Series, metrics: dict, show, per_row: int) -> None:
    items = list(metrics.items())
    for start in range(0, len(items), per_row):
        columns = st.columns(per_row)
        for column, (name, (label, explanation)) in zip(columns, items[start:], strict=False):
            growth = row[GROWTH[name]] if name in GROWTH else None
            column.metric(
                label,
                show(row[name]),
                delta=None if pd.isna(growth) else f"{growth:+.1f}% vs quarter before",
                delta_color="off",  # growth is not always good news
                help=explanation,
                border=True,
            )


def quarter_name(period: pd.Period) -> str:
    return f"{period.year}-Q{period.quarter}"


def trend(history: pd.DataFrame, column: str, title: str, unit: str, scale: float) -> alt.Chart:
    """Bars per quarter. Quarters without data keep an empty place on the axis."""
    periods = pd.PeriodIndex(pd.to_datetime(history["period"]), freq="Q")
    axis = [quarter_name(p) for p in pd.period_range(periods.min(), periods.max(), freq="Q")]
    points = pd.DataFrame({"Quarter": history["quarter"], "Value": history[column] / scale})
    dark = st.context.theme.type == "dark"
    return (
        alt.Chart(points.dropna(), title=title)
        .mark_bar(color="#338ced" if dark else "#257de0", size=24, cornerRadiusEnd=4)
        .encode(
            x=alt.X("Quarter:N", scale=alt.Scale(domain=axis), title=None, axis={"labelAngle": 0}),
            y=alt.Y("Value:Q", title=unit, axis={"tickCount": 4}),
            tooltip=["Quarter", alt.Tooltip("Value:Q", title=unit, format=",.2f")],
        )
        .properties(height=240)
    )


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
cards(selected, AMOUNTS, rupiah, per_row=5)
if selected["rasio_meragukan"]:
    st.warning(
        f"**The published ratios for this quarter may be wrong.** Published NPF gross is "
        f"{percent(selected['npf_gross_persen'])}, but the bank's own asset quality report gives "
        f"{percent(selected['npf_gross_hitung_persen'])}. All ratios are shown as published, "
        "without correction.",
        icon="⚠️",
    )
cards(selected, RATIOS, percent, per_row=4)

st.subheader("Trend")
charts = [
    ("total_aset_rupiah", "Total assets", "billion rupiah", 1e9),
    ("laba_bersih_kuartal_rupiah", "Net profit of each quarter alone", "billion rupiah", 1e9),
    ("npf_gross_hitung_persen", "NPF gross, our calculation", "% of financing", 1),
]
for place, chart in zip(st.columns(len(charts)), charts, strict=True):
    place.altair_chart(trend(history, *chart))
st.caption("An empty place means that quarter is not loaded or cannot be calculated yet.")

st.subheader("All available quarters")
table = pd.DataFrame({"Quarter": history["quarter"]})
table["Note"] = history["rasio_meragukan"].map({True: "⚠️ Ratios doubtful", False: ""})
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
