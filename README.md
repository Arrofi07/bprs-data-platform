# BPRS Data Platform

[![Checks and build](https://github.com/Arrofi07/bprs-data-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Arrofi07/bprs-data-platform/actions/workflows/ci.yml)

Indonesian Islamic rural banks (BPRS) must publish a financial report every quarter. The
regulator, OJK, shows them on its website one bank and one quarter at a time, which makes it
hard to see how a bank develops or to compare it with others.

This project collects the reports of 31 banks since 2020, turns them into tested tables on AWS,
and shows them in a public dashboard: **https://bprs-dashboard.streamlit.app**

The dashboard also ranks each bank among banks of similar size. The published ratios follow
different formulas, so the ranking uses one own formula for all banks.

![Dashboard with the trend and key figures of one bank and its rank among large banks](docs/dashboard.png)

**Built with** Python, SQL, dbt, AWS (S3, Athena, Glue, DynamoDB, CloudWatch), Terraform,
Airflow, Docker, GitHub Actions and Streamlit.

## Architecture

```mermaid
flowchart TB
    OJK["OJK website<br/>9 Excel reports per bank and quarter"]
    LOAD["<b>Laptop</b>, started by hand<br/>bprs run or Airflow:<br/>find missing reports, download, check"]

    subgraph store["AWS storage"]
        direction LR
        BRONZE[("S3 bronze<br/>original Excel files")]
        SILVER[("S3 silver<br/>one Parquet table")]
        STATE[("DynamoDB<br/>what is loaded")]
    end

    BUILD["<b>GitHub Actions</b>, every day<br/>dbt through Athena:<br/>build and test in a<br/>test database first"]
    REMIND["<b>GitHub Actions</b>, every day<br/>are new reports due?"]
    GOLD[("S3 gold<br/>key metrics")]
    ISSUE["GitHub issue<br/>as a reminder"]
    ALARM["CloudWatch alarm<br/>email after a few days<br/>without a sign of life"]
    DASH["Streamlit dashboard"]

    OJK --> LOAD
    LOAD --> BRONZE
    LOAD --> SILVER
    LOAD <--> STATE
    SILVER --> BUILD
    STATE --> REMIND
    BUILD -->|"only if all tests pass"| GOLD
    GOLD --> DASH
    REMIND --> ISSUE
    REMIND --> ALARM
```

1. **Load.** A planner compares what should exist with what is already loaded, and downloads only
   the difference. The original Excel files are kept, and their figures go into one table.
2. **Build.** dbt converts units, picks the key metrics and calculates growth. If new data or a
   code change breaks a test, the dashboard keeps showing the last good version.
3. **Watch.** The daily job opens an issue when new reports can be loaded. An alarm outside GitHub
   notices when the job itself stops.

## Main decisions

| Decision | Why | The price |
|---|---|---|
| Download on a laptop, everything else in the cloud | OJK's website does not answer servers on AWS. The block is respected, not bypassed | New reports are loaded by hand, about once per quarter |
| Plan from the state, not from the date | Failed, late and newly added reports are all found the same way, and an interrupted run continues where it stopped | A state table to maintain |
| S3 and Athena instead of a database server | Nothing runs when nobody asks; estimated at under $1 per month | Slower queries, so the dashboard keeps its data for an hour |
| Build in a test database first | A bad file or a bad change never reaches the dashboard | Every build runs twice |
| GitHub Actions instead of a server for Airflow | A daily job of a few minutes does not need one | GitHub sometimes starts hours late, which is harmless for quarterly data |
| Rank banks by our own 12-month calculation | Some banks count from January, others over 12 months, so published ratios cannot be compared fairly | The ranked figures can differ from the published ones |
| Show impossible figures as published, with a warning | The source stays visible | Not every mistake is detected |

Airflow runs in Docker on the laptop and does the same as `bprs run`, with one task per bank and
quarter. For this amount of data the command alone is enough; Airflow is included to show the
workflow with an orchestrator. All decisions with their alternatives are in
[docs/design.md](docs/design.md#12-decision-log).

## What the data can and cannot tell

- The reports are published by the banks and marked "unaudited by OJK". Some contain clear
  mistakes, such as a problem financing ratio of 965%. The dashboard shows ratios as published,
  and warns when one is impossible or far from what the bank's other reports give. Smaller
  mistakes are not detected.
- The banks were chosen evenly by size, not by their results, but they are 31 of the 174 banks
  that reported in June 2026 ([list](docs/bank_sizes.csv)). Banks that closed since 2020 are
  missing, so the figures may look better than the whole sector.
- The latest two quarters are checked again for corrections. Later changes to older reports are
  not noticed.
- Deposits, financing, growth and the ranked ratios are own calculations from the published
  accounts. A rank covers only the 31 banks, and a good rank does not prove that a bank is healthy.

## Run it

This part needs only [uv](https://docs.astral.sh/uv/), no AWS account. It downloads one report,
turns it into a CSV file and runs the tests:

```
uv run bprs fetch --bank 620004 --name "PT Bank Perekonomian Rakyat Syariah Amanah Ummah" --period 2023-09
uv run bprs parse --bank 620004 --period 2023-09 --csv data/report.csv
uv run pytest
```

With the AWS resources from `infra/terraform` and a login (`export AWS_PROFILE=bprs`):

```
uv run bprs plan --data s3://<bucket>/dev        # what is loaded, what is missing
uv run bprs run --data s3://<bucket>/dev         # load what is missing
uv run bprs transform --data s3://<bucket>/dev   # build and test the tables
uv run streamlit run dashboard/app.py
```

Loading with Airflow instead: `docker compose up -d --build`, open http://localhost:8080 and
trigger `bprs_extract`.

### Add a bank

1. Add its code and its exact name at OJK to `config/pipeline.yml`.
2. Load its history with `bprs run`, repeated until `bprs plan` shows nothing due.
3. Make it visible to Athena: `cd infra/terraform && terraform apply`. The plan should show one
   change and nothing destroyed.
4. Test it without touching the dashboard:
   `uv run dbt build --target test --project-dir dbt --profiles-dir dbt`
5. Push the new list. GitHub builds and tests everything again, then updates the dashboard.

| Folder | Content |
|---|---|
| `src/bprs` | Python package and command line tool: download, parse, plan, remind |
| `dbt` | Models and tests from the raw lines to the key metrics |
| `dashboard` | Streamlit page |
| `airflow` | Workflows for the same steps |
| `infra/terraform` | All AWS resources |
| `config/pipeline.yml` | List of banks and settings |
| `docs/design.md` | Full design: data model, plan, risks and decisions |

This is an independent project, not affiliated with OJK or the banks.
