"""The dashboard page with a fake Athena, so no AWS access is needed."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import streamlit as st
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parents[1] / "dashboard" / "app.py")
OLD = {
    "bank_code": "1",
    "bank_name": "Bank A",
    "period": "2023-09-30",
    "quarter": "2023-Q3",
    "total_aset_rupiah": "4.3427244E11",
    "dana_pihak_ketiga_rupiah": "3.8E11",
    "pembiayaan_rupiah": "3.0E11",
    "laba_bersih_rupiah": "7.5E9",
    "laba_bersih_kuartal_rupiah": None,
    "total_aset_qoq_persen": None,
    "dana_pihak_ketiga_qoq_persen": None,
    "pembiayaan_qoq_persen": None,
    "total_aset_yoy_persen": None,
    "dana_pihak_ketiga_yoy_persen": None,
    "pembiayaan_yoy_persen": None,
    "kpmm_persen": "20.78",
    "npf_net_persen": "1.5",
    "npf_gross_persen": None,
    "roa_persen": "2.98",
    "bopo_persen": "74.49",
    "fdr_persen": "72.78",
    "cash_ratio_persen": "19.65",
    "npf_gross_hitung_persen": "3.91",
    "rasio_meragukan": "false",
    "roa_hitung_persen": "2.9",
    "bopo_hitung_persen": "75.1",
    "roa_meragukan": "false",
    "bopo_meragukan": "false",
    "kpmm_meragukan": "false",
    "fdr_meragukan": "false",
    "size_group": "large",
    "roa_peringkat": None,
    "roa_jumlah_bank": "1",
    "bopo_peringkat": None,
    "bopo_jumlah_bank": "1",
    "npf_gross_peringkat": None,
    "npf_gross_jumlah_bank": "1",
}
LATER_COLUMNS = list(OLD)[list(OLD).index("roa_hitung_persen") :]
NEW = OLD | {
    "period": "2024-12-31",
    "quarter": "2024-Q4",
    "total_aset_rupiah": "5.3081601239E11",
    "laba_bersih_kuartal_rupiah": "-2.849E10",
    "total_aset_qoq_persen": "8.49",
    "total_aset_yoy_persen": "17.18",
    "npf_gross_persen": "0.31",
    "npf_gross_hitung_persen": "32.65",
    "rasio_meragukan": "true",
}


def open_page(state="SUCCEEDED", new=NEW, columns=tuple(OLD), others=()):
    rows = [columns, *([bank[name] for name in columns] for bank in (OLD, new, *others))]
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
    assert page.subheader[1].value == "2024-Q4, as of 31 December 2024"
    assert metrics["Total assets"] == "Rp 530.8 bn"
    assert metrics["Net profit, this quarter"] == "-Rp 28.5 bn"
    assert page.metric[0].delta == "+17.2% vs year before"
    page.selectbox[2].select("Quarter before").run()
    assert page.metric[0].delta == "+8.5% vs quarter before"


def test_switching_quarter_changes_every_card():
    page, _ = open_page()
    page.selectbox[1].select("2023-Q3").run()
    metrics = {m.label: m.value for m in page.metric}
    assert page.subheader[1].value == "2023-Q3, as of 30 September 2023"
    assert metrics["Total assets"] == "Rp 434.3 bn"
    assert metrics["NPF gross, published"] == "Not available"
    assert metrics["Net profit, this quarter"] == "Not available"
    assert page.metric[0].delta == ""


def test_sections_are_in_order():
    page, _ = open_page()
    assert [header.value for header in page.subheader] == [
        "Trend",
        "2024-Q4, as of 31 December 2024",
        "Other figures, 2024-Q4",
        "Compared with other large banks, 2024-Q4",
        "All available quarters",
    ]
    main = [metric.label for metric in page.metric][:3]
    assert main == ["Total assets", "Customer deposits", "Financing"]


def test_failed_query_shows_a_message():
    page, metrics = open_page(state="FAILED")
    assert "could not be loaded" in page.error[0].value
    assert not metrics


def test_doubtful_ratios_show_a_warning_and_stay_uncorrected():
    page, metrics = open_page()
    assert "0.31%" in page.warning[0].value and "32.65%" in page.warning[0].value
    assert metrics["NPF gross, published"] == "0.31%"
    page.selectbox[1].select("2023-Q3").run()
    assert not page.warning


def test_warning_names_an_impossible_npf_net():
    impossible = {
        "npf_net_persen": "965.0",
        "npf_gross_persen": "11.34",
        "npf_gross_hitung_persen": "11.4",
    }
    page, metrics = open_page(new=NEW | impossible)
    text = page.warning[0].value
    assert "NPF net (965.00%) is higher than NPF gross (11.34%)" in text
    assert "asset quality report" not in text
    assert metrics["NPF net"] == "965.00%"


def test_warning_names_every_other_doubtful_ratio():
    fine = {"npf_gross_persen": "3.0", "npf_gross_hitung_persen": "3.1"}
    wrong = {
        "roa_persen": "97.55",
        "roa_hitung_persen": "2.85",
        "roa_meragukan": "true",
        "bopo_persen": "0",
        "bopo_hitung_persen": None,
        "bopo_meragukan": "true",
        "kpmm_persen": "0",
        "kpmm_meragukan": "true",
        "fdr_persen": "1.3",
        "fdr_meragukan": "true",
    }
    page, metrics = open_page(new=NEW | fine | wrong)
    text = page.warning[0].value
    assert "ROA is 97.55%, but the bank's own profit and loss report gives about 2.85%" in text
    assert "BOPO is 0.00%, but the bank's own profit and loss report does not support" in text
    assert "KPMM is 0%" in text and "FDR is 1.30%" in text and "NPF" not in text
    assert metrics["ROA"] == "97.55%"


def test_page_works_with_tables_from_before_the_update():
    columns = [name for name in OLD if name not in LATER_COLUMNS]
    page, _ = open_page(columns=columns)
    assert "0.31%" in page.warning[0].value and "ROA" not in page.warning[0].value
    assert not any("Compared with" in header.value for header in page.subheader)


def test_rank_and_table_of_the_same_size_group():
    ranked = NEW | {
        "roa_hitung_persen": "2.76",
        "roa_peringkat": "2",
        "roa_jumlah_bank": "5",
        "npf_gross_peringkat": "5",
        "npf_gross_jumlah_bank": "5",
    }
    other = ranked | {
        "bank_name": "PT Bank Perekonomian Rakyat Syariah B",
        "total_aset_rupiah": "9E11",
        "roa_hitung_persen": "5.4",
        "roa_peringkat": "1",
        "fdr_persen": "1.3",
        "fdr_meragukan": "true",
    }
    small = other | {"bank_name": "Small bank", "size_group": "small"}
    earlier = other | {"bank_name": "Other quarter", "quarter": "2024-Q3"}
    page, metrics = open_page(new=ranked, others=(other, small, earlier))
    assert metrics["ROA, 12 months: 2.76%"] == "2nd of 5"
    assert metrics["NPF gross: 32.65%"] == "5th of 5"
    assert metrics["BOPO, 12 months: 75.10%"] == "No rank"
    table = page.dataframe[0].value
    assert list(table["Bank"]) == ["B", "➤ Bank A", "Median of the group"]
    assert list(table["ROA, 12 months"]) == ["5.40% (1st)", "2.76% (2nd)", "4.08%"]
    assert list(table["FDR"]) == ["1.30% ⚠️", "72.78%", "72.78%"]  # doubtful is not in the median


def test_only_the_doubtful_ratio_is_marked_in_the_table_of_quarters():
    def marked(**changes):
        page, _ = open_page(new=NEW | {"npf_gross_hitung_persen": "3.1"} | changes)
        table = page.dataframe[-1].value
        assert not table.iloc[1].astype(str).str.contains("⚠️").any()  # the other quarter is fine
        return [name for name in table if "⚠️" in str(table[name].iloc[0])]

    fine = {"npf_gross_persen": "3.0"}
    assert marked(**fine, kpmm_meragukan="true", roa_meragukan="true") == ["KPMM", "ROA"]
    assert marked(**fine, bopo_meragukan="true", fdr_meragukan="true") == ["BOPO", "FDR"]
    assert marked(npf_gross_persen="0.31", npf_net_persen="0.2") == ["NPF gross, published"]
    assert marked(npf_gross_persen="0.31", npf_net_persen="1.5") == ["NPF gross, published"]
    # a net just above our own gross is only rounding, when the published gross is the wrong one
    assert marked(npf_gross_persen="0.31", npf_net_persen="3.11") == ["NPF gross, published"]
    assert marked(**fine, npf_net_persen="965.0") == ["NPF net"]
    unknown = {"npf_gross_hitung_persen": None, "npf_net_persen": "4.0"}
    assert marked(**fine, **unknown) == ["NPF net", "NPF gross, published"]


def test_total_assets_chart_has_the_medians_of_the_size_group_and_of_all_banks():
    others = [
        NEW | {"bank_name": "Large", "total_aset_rupiah": "2E11"},
        NEW | {"bank_name": "Larger", "total_aset_rupiah": "3E11"},
        NEW | {"bank_name": "Small", "total_aset_rupiah": "1E9", "size_group": "small"},
    ]
    page, _ = open_page(others=others)
    charts = [chart.proto for chart in page.get("vega_lite_chart")]
    assert "Median of large banks" in charts[0].spec and "Median of all banks" in charts[0].spec
    assert not any("Median" in chart.spec for chart in charts[1:])
    note = " ".join(caption.value for caption in page.caption)
    assert "**small** under Rp 75 bn" in note and "in the group **large**" in note
