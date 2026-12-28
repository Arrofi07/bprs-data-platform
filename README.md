# BPRS Data Platform

Collects the quarterly financial reports that Indonesian Islamic rural banks (BPRS)
publish through OJK, and turns them into tested tables on AWS and a dashboard.

```
OJK → laptop → S3 (Excel → Parquet) → Athena + dbt → Streamlit dashboard
```

**Live dashboard:** https://bprs-dashboard.streamlit.app

**Status:** Phase 4 of 6 is done: three banks with their full history since 2020, loaded with
Airflow. A daily job on GitHub comes next. Plan, data model and decisions:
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
is missing, and remembers the result in DynamoDB. Then dbt builds the tables:

```
uv run bprs plan --data s3://<bucket>/dev
uv run bprs run --data s3://<bucket>/dev
uv run dbt build --project-dir dbt --profiles-dir dbt
uv run streamlit run dashboard/app.py
```

Or use Airflow, which does the same in Docker with your `aws login`. It has two
workflows, started by hand: `bprs_extract` loads what is missing (like `bprs run`), then
starts `bprs_transform`, which runs dbt if there is new data:

```
docker compose up -d --build     # then open http://localhost:8080
docker compose down
```

The data comes from public OJK reports, which are marked "unaudited by OJK". This is an
independent project, not affiliated with OJK or the banks.
