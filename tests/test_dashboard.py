"""The dashboard page with a fake Athena, so no AWS access is needed."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import streamlit as st
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parents[1] / "dashboard" / "app.py")
HEADER = (
    "bank_code bank_name period quarter total_aset_rupiah dana_pihak_ketiga_rupiah "
    "pembiayaan_rupiah laba_bersih_rupiah kpmm_persen npf_net_persen npf_gross_persen "
    "roa_persen bopo_persen fdr_persen cash_ratio_persen"
).split()
OLD = "1|Bank A|2023-09-30|2023-Q3|4.3427244E11|3.8E11|3.0E11|7.5E9|20.78|1.5||2.98|74|72|19"
NEW = "1|Bank A|2024-12-31|2024-Q4|5.3081601239E11|4.8E11|3.7E11|8.8E9|18.9|1.4|3.63|2|79|71|27"


def open_page(state="SUCCEEDED"):
    rows = [HEADER, *([cell or None for cell in line.split("|")] for line in (OLD, NEW))]
    data = [{"Data": [{"VarCharValue": c} if c else {} for c in row]} for row in rows]
    athena = MagicMock()
    athena.get_query_execution.return_value = {"QueryExecution": {"Status": {"State": state}}}
    athena.get_paginator.return_value.paginate.return_value = [{"ResultSet": {"Rows": data}}]
    st.cache_data.clear()
    with patch("boto3.client", return_value=athena):
        page = AppTest.from_file(APP, default_timeout=30).run()
        assert not page.exception
        return page, {m.label: m.value for m in page.metric}


def test_shows_the_latest_quarter_first():
    page, metrics = open_page()
    assert page.subheader[0].value == "2024-Q4: figures as of 31 December 2024"
    assert metrics["Total assets"] == "Rp 530.8 bn"
    assert metrics["NPF gross"] == "3.63%"


def test_switching_quarter_changes_every_card():
    page, _ = open_page()
    page.selectbox[1].select("2023-Q3").run()
    metrics = {m.label: m.value for m in page.metric}
    assert page.subheader[0].value == "2023-Q3: figures as of 30 September 2023"
    assert metrics["Total assets"] == "Rp 434.3 bn"
    assert metrics["NPF gross"] == "Not published"


def test_failed_query_shows_a_message():
    page, metrics = open_page(state="FAILED")
    assert "could not be loaded" in page.error[0].value
    assert not metrics
