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
GROWTH = ("total_aset", "dana_pihak_ketiga", "pembiayaan")
COMPARISONS = {"Year before": "yoy", "Quarter before": "qoq"}
RATIOS = {
    "npf_net_persen": ("NPF net", "Problem financing after provisions, share of all financing"),
    "npf_gross_persen": ("NPF gross, published", "Problem financing before provisions"),
    "npf_gross_hitung_persen": (
        "NPF gross, our calculation",
        "Substandard, doubtful and loss financing from the asset quality report, "
        "divided by all financing",
    ),
    "kpmm_persen": ("KPMM", "Capital adequacy: capital compared with risk-weighted assets"),
    "roa_persen": ("ROA", "Return on assets"),
    "bopo_persen": ("BOPO", "Operating costs compared with operating income; lower is better"),
    "fdr_persen": ("FDR", "Financing compared with deposits, as published by OJK"),
    "cash_ratio_persen": ("Cash ratio", "Liquid assets compared with short-term liabilities"),
}
MAIN = {f"{name}_rupiah": AMOUNTS[f"{name}_rupiah"] for name in GROWTH}
OTHER = {name: text for name, text in AMOUNTS.items() if "laba" in name} | RATIOS
OWN_RATIOS = ["roa_hitung_persen", "bopo_hitung_persen"]
MARKS = [f"{name}_meragukan" for name in ("rasio", "roa", "bopo", "kpmm", "fdr")]
# Ranked by our own calculation: name -> (label, explanation)
RANKED = {
    "roa": (
        "ROA, 12 months",
        "Profit before tax of the last 12 months, divided by average total assets. "
        "Higher is better.",
    ),
    "bopo": (
        "BOPO, 12 months",
        "Operating costs and the customers' share of the profit, divided by operating income "
        "of the last 12 months. Lower is better.",
    ),
    "npf_gross": ("NPF gross", "Problem financing, divided by all financing. Lower is better."),
}
RANKS = [f"{name}_{part}" for name in RANKED for part in ("peringkat", "jumlah_bank")]
SIZES = {
    "small": "under Rp 75 bn",
    "medium": "Rp 75 bn to under Rp 200 bn",
    "large": "Rp 200 bn or more",
}
# Heights in pixels. The three main cards together are as high as the charts beside them.
MAIN_CHART_HEIGHT = 320
CHART_HEIGHT = 260
CARD_HEIGHT = 188
NEW_COLUMNS = ["size_group", *OWN_RATIOS, *MARKS, *RANKS]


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
    growth = [f"{name}_{kind}_persen" for name in GROWTH for kind in COMPARISONS.values()]
    numbers = [*AMOUNTS, *growth, *RATIOS]
    data[numbers] = data[numbers].apply(pd.to_numeric)
    # After an update this page can be newer than the tables for a few minutes
    data = data.reindex(columns=[*data.columns, *(c for c in NEW_COLUMNS if c not in data)])
    data[OWN_RATIOS + RANKS] = data[OWN_RATIOS + RANKS].apply(pd.to_numeric)
    data[MARKS] = data[MARKS] == "true"
    return data


def rupiah(value: float) -> str:
    if pd.isna(value):
        return "Not available"
    return f"{'-' if value < 0 else ''}Rp {abs(value) / 1e9:,.1f} bn"


def percent(value: float) -> str:
    return "Not available" if pd.isna(value) else f"{value:.2f}%"


def main_cards(row: pd.Series, compare: str) -> None:
    """The three large figures below each other, with their growth."""
    for name, (label, explanation) in MAIN.items():
        growth = row[f"{name.removesuffix('_rupiah')}_{COMPARISONS[compare]}_persen"]
        st.metric(
            label,
            rupiah(row[name]),
            delta=None if pd.isna(growth) else f"{growth:+.1f}% vs {compare.lower()}",
            delta_color="off",  # growth is not always good news
            help=explanation,
            border=True,
            height=CARD_HEIGHT,
        )


def other_cards(row: pd.Series, per_row: int = 5) -> None:
    items = list(OTHER.items())
    for start in range(0, len(items), per_row):
        for column, (name, (label, explanation)) in zip(
            st.columns(per_row), items[start:], strict=False
        ):
            show = rupiah if name.endswith("_rupiah") else percent
            column.metric(label, show(row[name]), help=explanation, border=True)


def doubts(row: pd.Series) -> str:
    """Why the ratios are doubtful. The rules are in dbt, fct_bank_quarter_metrics.sql."""
    net, gross = row["npf_net_persen"], row["npf_gross_persen"]
    own = row["npf_gross_hitung_persen"]
    reasons = []
    if abs(gross - own) > 1:
        reasons.append(
            f"Published NPF gross is {percent(gross)}, but the bank's own asset quality report "
            f"gives {percent(own)}."
        )
    if net > gross:
        reasons.append(
            f"NPF net ({percent(net)}) is higher than NPF gross ({percent(gross)}), "
            "which is not possible."
        )
    else:
        for label, value in (("net", net), ("gross", gross)):
            if value < 0 or value > 100:
                reasons.append(f"NPF {label} is {percent(value)}, which is not possible.")
    for name in ("roa", "bopo"):
        if row[f"{name}_meragukan"]:
            own = row[f"{name}_hitung_persen"]
            result = "does not support that" if pd.isna(own) else f"gives about {percent(own)}"
            reasons.append(
                f"Published {name.upper()} is {percent(row[f'{name}_persen'])}, but the bank's own "
                f"profit and loss report {result}."
            )
    if row["kpmm_meragukan"]:
        reasons.append("KPMM is 0%, although the balance sheet shows capital.")
    if row["fdr_meragukan"]:
        reasons.append(
            f"FDR is {percent(row['fdr_persen'])}, although the balance sheet shows financing."
        )
    return " ".join(reasons)


def doubtful_ratios(row: pd.Series) -> set[str]:
    """The published ratios to mark, by the same rules as doubts()."""
    marked = {
        f"{name}_persen" for name in ("roa", "bopo", "kpmm", "fdr") if row[f"{name}_meragukan"]
    }
    net, gross = row["npf_net_persen"], row["npf_gross_persen"]
    own = row["npf_gross_hitung_persen"]
    if gross < 0 or gross > 100 or abs(gross - own) > 1:
        marked.add("npf_gross_persen")
    if net < 0 or net > 100:
        marked.add("npf_net_persen")
    if net > gross:  # one of the two is wrong: our own calculation shows which one
        if pd.isna(own):
            marked |= {"npf_net_persen", "npf_gross_persen"}
        elif "npf_gross_persen" not in marked or net > own + 1:
            marked.add("npf_net_persen")
    return marked


def ordinal(rank: float) -> str:
    """1 -> 1st. A size group has far fewer than 21 banks."""
    return f"{rank:.0f}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(rank, 'th') }"


def show_ranks(row: pd.Series, banks: pd.DataFrame) -> None:
    """Rank of the bank and a table of its size group in the same quarter."""
    size = row["size_group"]
    group = banks[(banks["size_group"] == size) & (banks["quarter"] == row["quarter"])]
    st.subheader(f"Compared with other {size} banks, {row['quarter']}")
    for column, (name, (label, explanation)) in zip(
        st.columns(len(RANKED)), RANKED.items(), strict=True
    ):
        rank = row[f"{name}_peringkat"]
        column.metric(
            f"{label}: {percent(row[f'{name}_hitung_persen'])}",
            "No rank" if pd.isna(rank) else f"{ordinal(rank)} of {row[f'{name}_jumlah_bank']:.0f}",
            help=explanation,
            border=True,
        )

    group = group.sort_values("total_aset_rupiah", ascending=False)
    names = group["bank_name"].str.replace("PT Bank Perekonomian Rakyat Syariah ", "")
    table = pd.DataFrame(
        {"Bank": names.where(group["bank_name"] != row["bank_name"], "➤ " + names)}
    )
    middle = {"Bank": "Median of the group"}
    table["Total assets"] = group["total_aset_rupiah"].map(rupiah)
    middle["Total assets"] = rupiah(group["total_aset_rupiah"].median())
    for name, (label, _) in RANKED.items():
        values, ranks = group[f"{name}_hitung_persen"], group[f"{name}_peringkat"]
        table[label] = [
            percent(value) if pd.isna(rank) else f"{percent(value)} ({ordinal(rank)})"
            for value, rank in zip(values, ranks, strict=True)
        ]
        middle[label] = percent(values.median())
    for name in ("kpmm", "fdr", "cash_ratio"):
        label, values = RATIOS[f"{name}_persen"][0], group[f"{name}_persen"]
        doubtful = group.get(f"{name}_meragukan", pd.Series(False, index=group.index))
        table[label] = values.map(percent) + doubtful.map({True: " ⚠️", False: ""})
        middle[label] = percent(values[~doubtful].median())
    st.dataframe(pd.concat([table, pd.DataFrame([middle])]), hide_index=True)
    st.caption(
        f"1st is best. The rank covers only the {banks['bank_name'].nunique()} banks on this "
        "page, not all BPRS, and needs at least 5 banks with a value. ROA, BOPO and NPF gross are "
        "our own calculation with one formula for every bank, so they can differ from the "
        "published ratios. KPMM, FDR and cash ratio are as published and have no rank, because "
        "more is not always better. Look at the three ranks together: one-off income can lift ROA "
        "and BOPO of a bank in trouble."
    )


def quarter_name(period: pd.Period) -> str:
    return f"{period.year}-Q{period.quarter}"


def trend(
    history: pd.DataFrame,
    column: str,
    title: str,
    unit: str,
    scale: float,
    groups: dict[str, pd.DataFrame] | None = None,
) -> alt.Chart | alt.LayerChart:
    """Bars per quarter. Quarters without data keep an empty place on the axis.

    groups: name -> its banks. Adds a line with the median of each group (at most two).
    """
    periods = pd.PeriodIndex(pd.to_datetime(history["period"]), freq="Q")
    axis = [quarter_name(p) for p in pd.period_range(periods.min(), periods.max(), freq="Q")]
    points = pd.DataFrame({"Quarter": history["quarter"], "Value": history[column] / scale})
    dark = st.context.theme.type == "dark"
    colors = ["#338ced", "#f08a4b", "#f2f2f2"] if dark else ["#257de0", "#d9581c", "#1f1f1f"]
    labels = {"labelAngle": 0}
    if len(axis) > 8:  # no room for every quarter: write only the year, below its Q1
        labels |= {
            "values": [name for name in axis if name.endswith("Q1")],
            "labelExpr": "slice(datum.value, 0, 4)",
        }
    x = alt.X("Quarter:N", scale=alt.Scale(domain=axis), title=None, axis=labels)
    y = alt.Y("Value:Q", title=unit, axis={"tickCount": 4})
    value = alt.Tooltip("Value:Q", title=unit, format=",.2f")
    bars = (
        alt.Chart(points.dropna(), title=title)
        .mark_bar(
            color=colors[0],
            width={"band": 0.7},  # share of the room per quarter, so bars fit every screen
            cornerRadiusEnd=2,
        )
        .encode(x=x, y=y, tooltip=["Quarter", value])
    )
    if not groups:
        return bars.properties(height=CHART_HEIGHT)

    names = ["This bank", *(f"Median of {name}" for name in groups)]
    color = alt.Color(
        "Series:N",
        scale=alt.Scale(domain=names, range=colors[: len(names)]),
        legend=alt.Legend(orient="top", title=None, columns=2),  # fits on a phone
    )
    layers = [bars.transform_calculate(Series=f"'{names[0]}'").encode(color=color)]
    for name, banks in zip(names[1:], groups.values(), strict=True):
        medians = (banks.groupby("quarter")[column].median() / scale).reindex(axis).dropna()
        layers.append(
            alt.Chart(pd.DataFrame({"Quarter": medians.index, "Value": medians.values}))
            .mark_line(strokeWidth=2.5, point={"size": 30})
            .transform_calculate(Series=f"'{name}'")
            .encode(x=x, y=y, color=color, tooltip=["Series:N", "Quarter:N", value])
        )
    return alt.layer(*layers).properties(height=MAIN_CHART_HEIGHT)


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

bank_filter, quarter_filter, compare_filter = st.columns([3, 1, 1])
bank = bank_filter.selectbox("Bank", data["bank_name"].unique())
history = data[data["bank_name"] == bank].sort_values("period", ascending=False)
quarter = quarter_filter.selectbox("Quarter", history["quarter"])
compare = compare_filter.selectbox("Compare with", COMPARISONS)
selected = history[history["quarter"] == quarter].iloc[0]

size = selected["size_group"]
same_size = data[data["size_group"] == size] if pd.notna(size) else None
groups = {} if same_size is None else {f"{size} banks": same_size}
groups["all banks"] = data
left, right = st.columns(2)
with left:
    st.subheader("Trend")
    st.altair_chart(
        trend(history, "total_aset_rupiah", "Total assets", "billion rupiah", 1e9, groups)
    )
    profit, financing = st.columns(2)
    profit.altair_chart(
        trend(
            history,
            "laba_bersih_kuartal_rupiah",
            "Net profit per quarter",
            "billion rupiah",
            1e9,
        )
    )
    financing.altair_chart(
        trend(
            history,
            "npf_gross_hitung_persen",
            "NPF gross, our calculation",
            "% of financing",
            1,
        )
    )
with right:
    period_end = pd.Timestamp(selected["period"])
    st.subheader(f"{quarter}, as of {period_end.day} {period_end:%B %Y}")
    main_cards(selected, compare)
st.caption(
    "An empty place in a chart means the report is missing at OJK or the figure cannot be "
    "calculated."
)
if same_size is not None:
    limits = ", ".join(f"**{name}** {limit}" for name, limit in SIZES.items())
    st.caption(
        f"Size groups by total assets: {limits}. This bank is in the group **{size}**. "
        "The latest quarter of a bank decides its group for all quarters. The limits are our own, "
        "not an official OJK classification. The median is the bank in the middle: half of the "
        f"banks are larger, half are smaller. All banks means the {data['bank_name'].nunique()} "
        "banks on this page."
    )

st.subheader(f"Other figures, {quarter}")
if selected["rasio_meragukan"]:
    st.warning(
        f"**The published ratios for this quarter may be wrong.** {doubts(selected)} "
        "All ratios are shown as published, without correction.",
        icon="⚠️",
    )
other_cards(selected)
if same_size is not None:
    show_ranks(selected, data)

st.subheader("All available quarters")
table = pd.DataFrame({"Quarter": history["quarter"]})
doubtful = [doubtful_ratios(row) for _, row in history.iterrows()]
for name, (label, _) in AMOUNTS.items():
    table[label] = history[name].map(rupiah)
for name, (label, _) in RATIOS.items():
    marks = [" ⚠️" if name in marked else "" for marked in doubtful]
    table[label] = history[name].map(percent) + marks
st.dataframe(table, hide_index=True)
st.caption(
    "⚠️ marks a published ratio that is impossible or far from what the bank's other reports "
    "give. Choose the quarter at the top of the page to read the reason."
)

st.caption(
    "Source: quarterly reports published by OJK (cfs.ojk.go.id), marked 'unaudited by OJK'. "
    "bn = billion rupiah. Deposits and financing are our own sums of published accounts. "
    "This is an independent project, not affiliated with OJK or the banks."
)
