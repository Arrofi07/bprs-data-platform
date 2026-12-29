# BPRS Data Platform

Collects the quarterly financial reports that Indonesian Islamic rural banks (BPRS)
publish through OJK, and turns them into tested tables on AWS and a dashboard.

```
OJK → laptop → S3 (Excel → Parquet) → Athena + dbt → Streamlit dashboard
```

**Live dashboard:** https://bprs-dashboard.streamlit.app

**Status:** Phase 4 of 6 is done: thirteen banks with their full history since 2020, loaded with
Airflow. A daily job on GitHub builds and tests the tables. Plan, data model and decisions:
[docs/design.md](docs/design.md).

| Folder | What it does |
|---|---|
| `src/bprs` | Command line tool: downloads reports and turns them into one table |
| `airflow` | Workflows that run these steps in order |
| `dbt` | Converts units, builds the key metrics and tests them |
| `dashboard` | Streamlit page that reads the finished table |
| `infra/terraform` | S3, Glue, Athena and DynamoDB |
| `config/pipeline.yml` | List of banks and batch settings |

## Run it

Needs [uv](https://docs.astral.sh/uv/). This part works without AWS:

```
uv run bprs fetch --bank 620004 --name "PT Bank Perekonomian Rakyat Syariah Amanah Ummah" --period 2023-09
uv run bprs parse --bank 620004 --period 2023-09 --csv data/report.csv
uv run pytest
```

With an AWS login (`export AWS_PROFILE=bprs`), `bprs run` finds and loads every quarter that
is missing, and remembers the result in DynamoDB. `bprs transform` then builds the tables with
dbt: first in a test database, and only if all tests pass, the live ones:

```
uv run bprs plan --data s3://<bucket>/dev
uv run bprs run --data s3://<bucket>/dev
uv run bprs transform --data s3://<bucket>/dev
uv run streamlit run dashboard/app.py
```

GitHub Actions runs `bprs transform` every day, so only the loading is started by hand. Airflow
can do that too, in Docker and with your `aws login`: its workflow `bprs_extract` does the same
as `bprs run`, with one task per bank and quarter:

```
docker compose up -d --build     # then open http://localhost:8080
docker compose down
```

The data comes from public OJK reports, which are marked "unaudited by OJK". This is an
independent project, not affiliated with OJK or the banks.
