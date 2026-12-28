# BPRS Data Platform

End-to-end data platform for the quarterly published financial reports of Indonesian
Islamic rural banks (BPRS) from OJK: a daily Airflow pipeline that lands raw reports
in S3, models them with dbt on Athena, tests data quality and serves a Streamlit
dashboard. Infrastructure on AWS is managed with Terraform and deployed via GitHub
Actions.

**Status:** design phase. See [docs/design.md](docs/design.md).
