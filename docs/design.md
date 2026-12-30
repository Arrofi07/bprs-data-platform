# BPRS Data Platform — Design

Status: **all phases built**; open: 7 days of unattended daily runs (Phase 5) · Last updated:
2026-12-31

An end-to-end data platform that collects quarterly published financial reports of
Indonesian Islamic rural banks (BPRS, *Bank Perekonomian Rakyat Syariah*) from the
OJK (Otoritas Jasa Keuangan) public reporting system, and turns them into tested,
analysis-ready tables on AWS, served through a dashboard.

The idea comes from an earlier desktop tool (the `ojk-scraping` repo) that
downloads one bank's reports into Excel and builds a trend workbook. That tool stays
as is; this project rebuilds the idea as a data platform.

---

## 1. Goals and non-goals

### Goals
- Ingest the 9 quarterly published reports for a configurable list of BPRS, from
  **2020-Q1 onward**, automatically and incrementally.
- Keep the source files as downloaded (bronze), a clean long-format dataset (silver),
  and modelled, tested marts (gold).
- Check, build and test the data every day without anyone's help, at almost no cost. Only
  the download is started by hand, because OJK does not answer AWS (decision 18).
- Follow practices used in professional data teams: infrastructure as code, CI/CD,
  no long-lived credentials (one documented exception, §7.2), data quality tests,
  alerting, cost controls.
- Serve key metrics (assets, deposits, financing, profit, NPF, FDR, ROA, BOPO, KPMM…)
  with growth and peer comparison in a Streamlit dashboard.

### Non-goals (v1)
- Periods before December 2019 (old OJK template BPS-900, see §2.3).
- Parsing the qualitative *Informasi Lainnya* report (management, shareholders):
  stored as raw files only.
- Real-time or intra-quarter data (the source is quarterly).
- Managed Airflow (MWAA) — too expensive for this scope.

---

## 2. Source system

### 2.1 Where the data comes from
OJK publishes the reports through a Microsoft SSRS ReportViewer at
`https://cfs.ojk.go.id/cfs/`. There is no official API. Each report is fetched in two
requests:

1. `GET ReportViewerForm.aspx?BankCodeNumber=<code>&BankCode=<exact name>&Month=<MM>&Year=<YYYY>&FinancialReportPeriodTypeCode=R&FinancialReportTypeCode=BPS-901-<type>`
   → the server renders the report and embeds a 32-hex `ControlID` in the page.
2. `GET Reserved.ReportViewerWebControl.axd?...&ControlID=<id>&OpType=Export&Format=EXCELOPENXML`
   → returns the report as `.xlsx`.

### 2.2 Reports (template BPS-901)

| code | type | report | parse kind | core |
|---|---|---|---|---|
| `posisi_keuangan` | 000001 | Laporan Posisi Keuangan (balance sheet) | single value column | yes |
| `laba_rugi` | 000002 | Laporan Laba Rugi (income statement) | single value column | yes |
| `kontinjensi` | 000009 | Komitmen dan Kontinjensi | single value column | |
| `rasio` | 000003 | Rasio Keuangan | single value column (%) | yes |
| `zakat_wakaf` | 000004 | Sumber dan Penyaluran Zakat dan Wakaf | single value column | |
| `dana_kebajikan` | 000005 | Sumber dan Penggunaan Dana Kebajikan | single value column | |
| `bagi_hasil` | 000006 | Distribusi Bagi Hasil (profit sharing) | multiple named columns | |
| `kualitas_aset` | 000007 | Kualitas Aset Produktif (asset quality) | L / DPK / KL / D / M / Jumlah | yes |
| `info_lainnya` | 000008 | Informasi Lainnya | raw only (qualitative) | |

A core report must contain rows for a bank-quarter to count as `loaded` (§5.3).

### 2.3 Known quirks
Learned from the earlier tool:
- **Quarterly only**: March, June, September, December.
- **Template change at Dec 2019** (POJK 37/2019): before that, OJK used BPS-900 with a
  combined asset-quality/ratio/other report. Starting at 2020-Q1 means every period
  uses BPS-901, so no old-template logic is needed.
- **Unit change at Dec 2024**: values switched from *Ribuan Rp.* (thousands) to
  *Satuan Rp.* (rupiah). The unit is printed in the report header; normalisation
  happens in dbt, not in the scraper.
- **Exact bank name required**: `BankCode` must match OJK's registered name exactly.
  A wrong name does not error; it silently returns no report.
- **Merged cells**: some rows have fewer values than headers. Values must be read by
  header column position, never by "first number in the row".
- **Footnotes**: every report ends with numbered disclaimer rows ("1. Laporan keuangan
  tahunan…") that the parser must stop at.
- **Repeated generic labels** ("Lainnya", "JUMLAH", "Total Penerimaan") appear under
  different parents, so accounts need a hierarchical key (§5.2).
- Each report header contains `"<code> - <bank name>"`, which lets us verify we got
  the bank we asked for.

Verified on 2026-12-26 (bank 620004, 2023-Q3, from a laptop):
- **Identical downloads produce different files**: two downloads of `rasio` had different
  file hashes but equal cell values, which confirms decision 11.
- **Two value columns**: `posisi_keuangan` and `laba_rugi` show the current quarter
  (*Posisi Tanggal Laporan*) and the same quarter a year earlier (*Posisi yang Sama
  Tahun Sebelumnya*). The parser must pick the first by its header.
- **Labels change over time**: in 2023-Q3 `rasio` has NPF net only, while 2024-Q4 also
  has NPF gross; the balance sheet total is *Total Liabilitas dan Ekuitas* in 2023-Q3 and
  *Total Liabilitas, Dana Syirkah Temporer dan Ekuitas* in 2024-Q4. Where NPF gross is
  missing it must be calculated from `kualitas_aset`.
- **OJK does not answer AWS**: EC2 in Stockholm (`eu-north-1`, 2026-12-26) and Jakarta
  (`ap-southeast-3`, 2026-12-27) both timed out connecting to `cfs.ojk.go.id` and
  `www.ojk.go.id`, while other sites worked. A laptop gets an answer (decision 18).

Verified on 2026-12-28 (3 banks, 2024-Q3 to 2025-Q2):
- **`laba_rugi` counts from January**: income, costs and profit start again every Q1.
  dbt derives the profit of each quarter alone (`int_quarterly_profit`).
- **Published ratios can be wrong**: bank 620006 reported 2024-Q4 ratios as decimals (NPF
  gross 0.31 instead of about 32.65%), and its 2025-Q1 NPF gross (29.66%) does not match
  its own asset quality report (40.31%). They are shown as published, with a warning
  (decision 22).
- **OJK is slow**: 5–15 seconds per report.

Verified on 2026-12-28 (3 banks, full history since 2020-Q1), all for bank 620006:
- **An asset quality report can be incomplete**: in 2025-Q4 *Piutang Murabahah* is all zeros
  there, but Rp 75 bn on the balance sheet. NPF gross is not calculated when the report
  covers less than 90% of the financing on the balance sheet (decision 23).
- **Reports can be missing**: 2026-Q2 has no `kualitas_aset`, 2026-Q3 has no reports yet.
- **2024-Q1 ratios are doubtful too**: published NPF gross is 30.73%, its own asset quality
  report gives 20.47%.

### 2.4 Politeness
A run handles at most 30 bank-quarters: 30 × 9 reports × 2 requests = **540 requests**,
with a fixed delay between requests and bounded retries. Outside the backfill, only a new
quarter, a retry or the monthly recheck makes requests. Loaded files are only downloaded
again by the recheck (§4.2).

---

## 3. Architecture

A shorter version for readers is in the [README](../README.md#architecture).

```
LAPTOP, started by hand after a reminder        GITHUB ACTIONS, every day and after a merge
┌────────────────────────────────────┐         ┌───────────────────────────────────────────┐
│ bprs run, or Airflow: bprs_extract │         │ is gold up to date? if not:               │
│   plan → load_unit [per unit]      │         │   dbt build in a test database            │
│   OJK → .xlsx → Parquet            │         │   → only if all tests pass: live gold     │
└───────┬────────────────────┬───────┘         │ is a report due? → reminder (GitHub issue)│
        │ files              │ state           │ heartbeat                                 │
        ▼                    ▼                 └──────┬──────────────────────┬─────────────┘
   S3 bronze/, silver/   DynamoDB ◄───────────────────┘ (OIDC, no stored key)│
        │                                             ▼                      ▼
        └── Glue Data Catalog + Athena ──► S3 gold/   CloudWatch alarm → email if the
                                              │       heartbeat stops
                                              ▼
                              Streamlit dashboard (read-only IAM)
```

**Extraction runs on a laptop, not on AWS** (decision 18). The two halves never talk to each
other directly: they meet in S3 and DynamoDB (§4.3), so either side can be off without
losing work.

A **unit** is one (bank, quarter). It is the unit of work everywhere in the pipeline.

### Components

| Layer | Technology | Notes |
|---|---|---|
| Orchestration, laptop | `bprs run`, or Apache Airflow 3 (LocalExecutor) in Docker Compose | Both load the reports with the same code; Airflow's metadata DB is a Postgres container |
| Orchestration, cloud | GitHub Actions | Daily schedule: dbt, reminder, heartbeat |
| Data lake | S3 | bronze / silver / gold prefixes, versioning and encryption on, public access blocked |
| Catalog | AWS Glue Data Catalog | partition projection on silver, so no crawlers or `MSCK REPAIR` |
| Query engine | Amazon Athena | dedicated workgroups with a bytes-scanned limit |
| Transformation | dbt-core + dbt-athena | staging → intermediate → marts, plus tests |
| Pipeline state | DynamoDB (on-demand) | small table |
| Health check | CloudWatch alarm + SNS email | independent of GitHub: reacts when the heartbeat stops |
| Serving | Streamlit (Community Cloud) | read-only IAM user scoped to Athena + gold |
| IaC | Terraform (state in S3) | everything except the account bootstrap |
| CI/CD | GitHub Actions + OIDC | no AWS keys stored in GitHub |

The pipeline code is **orchestrator-agnostic**: Airflow tasks only call functions in
the `bprs` Python package, which also has a CLI. The same code can run from a laptop,
Airflow, or a GitHub Actions cron job.

---

## 4. Ingestion and scheduling

### 4.1 Batch strategy
Each run processes up to `max_units_per_run` units (default 30), across several
quarters if needed.

As of December 2026 there are 27 eligible quarters (2020-Q1 … 2026-Q3); 2026-Q4 becomes
eligible around 1 March 2027.

| Backfill | Units | Runs |
|---|---|---|
| First bank (620004), full history | 27 | 1 |
| The other two starting banks | 54 | 2 |
| 18 more banks | 486 | at least 17 |

The backfill of the first 21 banks (567 units) was finished on 2026-12-29, that of 10 more
(270 units) on 2026-12-31. With 31 banks, a new quarter is 31 units (two runs), and the monthly
recheck 62 units (three runs, about 1 h 15 min).

Loading is always started by hand. A daily check on GitHub reminds us when something is due;
most days nothing is.

### 4.2 Planner (state-driven, not date-driven)
The plan is computed from the state table, not from the run date:

1. Eligible quarters = `start_period` … the latest quarter whose end date +
   `publication_lag_days` (default 60) has passed.
2. A unit is **due** according to its status:

   | Status | Due again |
   |---|---|
   | no state yet | immediately |
   | `failed` | next run; after 4 failures in a row, alert and retry weekly |
   | `partial` | weekly |
   | `no_data` | weekly for 8 attempts, then monthly |
   | `loaded` | monthly recheck, latest 2 quarters only |
   | `unavailable` | never (set manually, with a reason) |

3. New units come first, then retries, then rechecks, each oldest quarter first. Take
   up to `max_units_per_run`. If nothing is due, the plan is an empty list.
4. A **recheck** downloads a loaded unit again and compares a hash of its cell values.
   If they changed, the new file replaces the old one; S3 versioning keeps the original. A
   missing or empty core report is no correction and replaces nothing.

Consequences:
- A failed or missed day skips nothing; the next run retries the same work.
- State is written as each unit finishes, so an interrupted run repeats only the units
  that were still in progress.
- A bank added to the config later is backfilled from 2020 automatically.
- A quarter that OJK publishes late is never dropped, and never blocks the queue.
- Corrections that a bank publishes later are picked up for the latest 2 quarters.

### 4.3 Airflow DAGs and the daily job

Two DAGs, because the two halves run in different places. They never pass files or
messages to each other: `bprs_extract` leaves its result in S3 and DynamoDB, and
`bprs_transform` looks there. Either side can be off without losing work.

**`bprs_extract`** (needs a connection that OJK answers)

| Task | What it does |
|---|---|
| `plan` | Run the planner; return a list of `{bank, period, reason}` units (may be empty) |
| `load_unit` (one per unit, one at a time) | Download, parse, write silver and save the state: `process_unit`, as `bprs run` does. Fails if the unit failed |
| `watcher` | Fail if any task above failed, so that the run is marked as failed |

**`bprs_transform`** (needs only AWS; does the same as the daily job on GitHub)

| Task | What it does |
|---|---|
| `dbt_build` | If silver, the dbt project or the bank list has changed since the last successful build: run dbt models and tests in the test database, then in the live one, then record what was built |
| `write_heartbeat` | Write the run heartbeat to DynamoDB, also after failures and skips |
| `watcher` | Fail if any task above failed |

Rules:
- **Download and parse stay one task.** A new file must be parsed before it may replace an
  old one, and the state is saved together with the result. If a run is killed, the state of
  the unit in progress is unchanged, so only that unit is repeated, and it reuses the files
  it already downloaded. A saved file that is damaged, belongs to another bank or quarter, or is
  a core report without rows is not reused: OJK is asked for it again.
- **OJK is asked by one task at a time**, and Airflow does not retry `load_unit`: the
  downloader already tries each report 3 times, and the planner retries on the next run.
- **If 3 units in a row fail, the rest are skipped** without contacting OJK, as in
  `bprs run`. Their state is not touched, so they stay due.
- **`dbt_build` depends on the data, not on the run.** A failed build is repeated on the
  next run even if no unit was due. A `dbt build` started by hand does not update
  `built_from`, so the daily job then builds once more, which is harmless.
- **`watcher`** is directly downstream of every other task and uses `one_failed`. Without it,
  a later task that succeeds would hide a failed one.
- `max_active_runs=1` and `catchup=False` for both DAGs. `bprs run` must not be started by
  hand while `bprs_extract` is running.

**The daily job on GitHub** (`.github/workflows/ci.yml`) runs `bprs transform` every day and
after every push to `main`. `bprs_extract` does not start dbt, so that only one place builds
gold. The DAG `bprs_transform` stays: it can be started by hand, and it is what a server
would run if we add one later (decision 26). All three use `bprs.transform.build_gold`.

### 4.4 Configuration (`config/pipeline.yml`)
```yaml
start_period: "2020-03"
publication_lag_days: 60
max_units_per_run: 30
failed_attempts_before_slowdown: 4
retry_after_days: 7
no_data_weekly_attempts: 8
slow_retry_days: 30        # no_data after the weekly attempts, and rechecks
recheck_quarters: 2
reminder_after_days: 7     # retries and rechecks; new quarters are reported at once
http: {request_delay_seconds: 1.0, timeout_seconds: 60, retries: 3}
banks:
  - {code: "620004", name: "PT Bank Perekonomian Rakyat Syariah Amanah Ummah"}
  - {code: "620002", name: "PT Bank Perekonomian Rakyat Syariah Amanah Rabbaniah"}
  - {code: "620006", name: "PT Bank Perekonomian Rakyat Syariah Hasanah Mandiri"}
  # … 18 more, see the file
```
The first three banks are the starting set; the others were added in Phase 6.

---

## 5. Data model

### 5.1 Storage layout (S3)
```
s3://<bucket>/<env>/bronze/ojk_bprs/period=2020-03-31/bank=620004/posisi_keuangan.xlsx
s3://<bucket>/<env>/silver/report_line/period=2020-03-31/bank=620004/data.parquet
s3://<bucket>/<env>/gold/...                         (managed by dbt-athena)
```
`<env>` is `dev`; there is no separate `prod` (§7.3). Glue databases: `bprs_<env>_silver`, `bprs_<env>_gold`.

Partition projection uses `enum` lists for both period and bank. Terraform generates
them from `config/pipeline.yml`, so a new bank becomes queryable with the same merge
that adds it.

### 5.2 Silver: `report_line`

| column | type | example | notes |
|---|---|---|---|
| bank_code | string | `620004` | partition |
| period | date | `2024-12-31` | partition (quarter end) |
| report_code | string | `kualitas_aset` | see §2.2 |
| line_no | int | `5` | order of the line in the source report |
| account_label | string | `a. Piutang Murabahah` | as printed |
| account_key | string | `piutang::piutang murabahah` | hierarchical, numbering removed, lower-case |
| metric | string | `dalam_perhatian_khusus` | see below |
| value | double | `15430341614` | exactly as reported |
| unit | string | `rupiah` | `rupiah`, `ribuan_rupiah`, `persen` |
| bank_name_in_report | string | `PT Bank … Amanah Ummah` | from the report header |
| source_file | string | `s3://…/kualitas_aset.xlsx` | lineage |
| ingested_at | timestamp | | |

**Metric names**: `nilai` for single-column reports; `lancar`,
`dalam_perhatian_khusus`, `kurang_lancar`, `diragukan`, `macet`, `jumlah` for asset
quality; `saldo_rata_rata`, `nisbah`, … for profit sharing. The abbreviation "DPK" is
not used in column or metric names, because it means both *Dalam Perhatian Khusus* and
*Dana Pihak Ketiga*.

**Account key**: built from the numbering hierarchy (top-level section → `1.` →
`a.` → generic rows), with numbering stripped. Subtotal rows (`Total …`, `Jumlah …`)
attach to their top-level section. This keeps keys stable when OJK inserts or
renumbers lines, and stops repeated labels from colliding.

### 5.3 Pipeline state: DynamoDB `bprs_<env>_ingestion_state`

| attribute | example |
|---|---|
| `bank_code` (partition key) | `620004` |
| `period` (sort key) | `2024-12-31` |
| `status` | `loaded` / `partial` / `no_data` / `failed` / `unavailable` |
| `attempts` | `1` (attempts in a row with the current status) |
| `last_attempt_at` | ISO timestamp |
| `hashes` | per report the hash of its cell values; a report without one is missing |
| `rows_loaded` | `412` |
| `reason` | why a unit is `unavailable`, or the last error |

Two extra items use `bank_code = "_pipeline"`; the planner ignores them:
- `period = "last_run"`: the run heartbeat for the health check.
- `period = "dbt"`: `silver_changed_at`, `built_with` (a hash of the files in `dbt/` and the bank codes; dbt is
  also due when it differs) and `built_from`: the value of
  `silver_changed_at` that was read just before the last successful build. dbt is due when
  the two differ. Comparing with the time of the build instead could miss a unit that was
  being saved while the build started.

Status rules:
- `loaded`: all core reports were parsed with rows, and every other report returned a
  file (which may be empty).
- `partial`: some reports loaded, but the unit does not meet the rule for `loaded`.
- `no_data`: OJK returned no report at all.
- `failed`: an unexpected error.
- `unavailable`: set manually when a report will never exist, e.g. the bank was not yet
  licensed.

### 5.4 Gold (dbt-athena)

| model | grain | description |
|---|---|---|
| `stg_report_line` | line × metric | Types cast; values converted to full rupiah (×1000 for `ribuan_rupiah`, ratios untouched) |
| `int_metric_values` | bank × quarter × metric | Key metrics picked by a seed of label patterns |
| `int_npf_gross` | bank × quarter | NPF gross calculated from `kualitas_aset`, compared with the published figure |
| `int_quarterly_profit` | bank × quarter | Standalone-quarter profit; `laba_rugi` counts from January (§2.3) |
| `int_own_ratios` | bank × quarter | Our own ROA and BOPO over the last 12 months, for the ranks and the warnings (Phase 6) |
| `dim_bank` | bank | code, latest name, first and latest quarter loaded, number of quarters, size group (from the latest total assets) |
| `dim_period` | quarter | year, quarter, quarter end date, label |
| `dim_account` | report × account_key | latest label, display order, parent |
| `fct_report_line` | line × metric | Full detail for drill-down |
| `fct_bank_quarter_metrics` | bank × quarter | total aset, dana pihak ketiga, pembiayaan, laba bersih, KPMM, NPF gross/net, ROA, BOPO, FDR, cash ratio + QoQ/YoY growth, our own ratios, a warning per doubtful ratio, size group and peer ranks |

Key metrics are defined in a seed `metric_definitions.csv`
(`metric, report_code, section, label_regex, expected_lines, required`), so they are matched by label
pattern (robust to OJK typos such as "Non Perfoming Financing") and can be changed
without code changes.

Peer rank compares banks within the same size group. The limits of the groups are in the seed
`size_groups.csv`, the rules in Phase 6.

---

## 6. Data quality

dbt tests, run whenever silver has changed since the last successful build, and in CI:

- **Schema**: unique / not_null on keys; accepted values for `report_code` and `unit`.
- **Balance sheet**: `Total Aset` equals the liabilities and equity total (its label
  varies, §2.3) for every bank and quarter.
- **Asset quality**: the five quality classes add up to `jumlah` for every account.
- **Metric definitions**: each definition matches the expected number of lines per
  bank-quarter, which catches OJK renaming a line. Only a published ratio may be missing, at up
  to 10% of the banks in a quarter, because single reports are incomplete (decision 34).
- **Own calculations**: NPF gross may be empty in at most 5% of all quarters; ROA and BOPO
  only where one of the last 4 quarters is missing. The costs behind BOPO must fit the single
  cost lines.
- **Doubtful ratios**: an NPF outside 0–100% must be marked as doubtful, and known mistakes and
  known correct values must be judged correctly. The list of marked quarters is a warning,
  not an error, because OJK really published these values.
- **Ranks**: a second calculation must give the same ranks.

The parser checks the **identity** before anything reaches silver: the bank code and the quarter in
the report header must be the ones we asked for.

The two sum tests allow a small rounding tolerance, because values before Dec 2024 are
reported in thousands. The tolerance is Rp 5,000 per check.

**Freshness** is not a dbt test: dbt is skipped when nothing changed, which is exactly
when data goes stale. The health check covers it instead (§7.5).

Parser unit tests (pytest) use real OJK `.xlsx` fixtures from before and after the
Dec 2024 unit change.

---

## 7. Infrastructure, security and operations

### 7.1 Terraform-managed resources

S3 buckets (versioning, encryption, public access block, lifecycle rules) · Glue databases
and the silver table (partition projection) · Athena workgroups · DynamoDB table · read-only
IAM user for the dashboard · OIDC provider and IAM role for GitHub · CloudWatch alarm and SNS
topic. The Terraform state is in the data bucket (`terraform/`).

`terraform apply` stays a manual step on the laptop. Doing it from GitHub would need a role
that may change almost everything in the account, from a public repository.

### 7.2 Security
- No root-account usage after setup; MFA on root; daily work through a federated login
  (`aws login`), without access keys.
- **GitHub uses OIDC**: it gets AWS access for one job at a time and stores no key. AWS
  accepts only jobs of this repository on `main`, so pull requests from strangers get nothing.
- The GitHub role may read silver and the state, run queries in one workgroup, write the live
  and test gold tables, and update only the `_pipeline` items. It cannot change bronze,
  silver or the state of a bank-quarter.
- **Exception**: Streamlit Community Cloud uses a read-only IAM access key, stored in
  Streamlit secrets, limited to the dashboard's Athena workgroup, its results location
  and gold, and rotated every 90 days.
- The Airflow page is only reachable from the laptop itself.

### 7.3 Environments
There is one set of data, named `dev`. A second copy for production would protect mainly
against a bad dbt change, and that is covered by a test database:

| | Live | Test |
|---|---|---|
| dbt target | `dev` → `bprs_dev_gold` | `test` → `bprs_test_gold` |
| Read by | the public dashboard | nobody |
| Built | after the test build passed | first, from the same silver |

Athena has no local equivalent, so both use real AWS resources (cost: cents).

### 7.4 CI/CD (GitHub Actions)
- **Pull request and push**: ruff, pytest. No AWS access.
- **Push to `main`, after the checks passed**: the same job as every day. It builds if silver,
  the `dbt/` folder or the bank list has changed since the last successful build.
- **Dashboard**: Streamlit Community Cloud updates itself from `main`.

### 7.5 Monitoring and alerting

| Problem | How we notice |
|---|---|
| dbt or a check fails | the GitHub job turns red and GitHub sends an email; the live tables stay as they were |
| A report is due | a GitHub issue *Reports are due* with the list; it closes by itself once they are loaded |
| The daily job no longer runs | the CloudWatch alarm sends an email after about 5 days without a heartbeat |
| Costs rise | AWS Budgets emails at $5 and $10 |

The alarm must not depend on GitHub: in public repositories GitHub switches a schedule off
after 60 days without activity, and the reminders would stop silently.

---

## 8. Cost estimate (rough, check current AWS pricing)

| Item | Estimate / month |
|---|---|
| S3 (MBs to a few hundred MB) | < $0.10 |
| Athena (MB-scale scans, $5/TB) | < $0.10 |
| DynamoDB, Glue Catalog, one CloudWatch alarm, SNS email | ~ $0 (free tiers) |
| Streamlit Community Cloud, GitHub Actions | $0 |
| **Total** | **under $1** |

Guardrails: Budget alerts at $5 and $10; Athena workgroup scan limit. A server for Airflow
would add about $3 per month (decision 26).

---

## 9. Repository layout

```
bprs-data-platform/
├─ infra/terraform/      # AWS infrastructure
├─ src/bprs/             # extract, parse, planner, state, storage (local | s3), transform, reminder, cli
├─ airflow/dags/         # bprs_extract.py, bprs_transform.py
├─ dbt/                  # dbt-athena project: models, seeds, tests
├─ dashboard/            # Streamlit app
├─ config/pipeline.yml   # bank list and batch settings
├─ tests/                # pytest + real xlsx fixtures
├─ docker-compose.yml, Dockerfile
├─ README.md             # for visitors: diagram, trade-offs, limits, how to run
├─ .github/workflows/
└─ docs/                 # design.md, list of bank sizes, picture of the dashboard
```

---

## 10. Delivery plan

The project is built in vertical slices: one bank and one quarter go all the way to a
live dashboard first, then the scope widens.

Rule: a phase starts only when every "Done when" item of the previous one is met. One
exception: Phase 6 was built while the 7 days of daily runs in Phase 5 were still open.

### Phase 0: AWS setup and OJK access test (go / no-go)
- Account security, budget alerts, AWS CLI login (`aws login`)
- Run both OJK requests (render + export) from a temporary EC2 instance
- Download the same report twice and compare the file hashes

**Done when**
- [x] A valid `.xlsx` for bank 620004, 2023-Q3 was downloaded (from a laptop; **AWS is
      blocked**, §2.3)
- [x] The bank name in its header matches the request
- [x] The region and the hash result are in the decision log
- [x] The temporary instances are terminated

**Result (2026-12-27):** the fallback applies. Extraction runs on a laptop and uploads to
S3; everything after bronze stays the same.

### Phase 1: One bank, one quarter, live dashboard
Scope: bank 620004, 2023-Q3, three reports (`posisi_keuangan`, `laba_rugi`, `rasio`)
- Extract and parse through the CLI, run from the laptop
- Minimal Terraform: S3, Glue, Athena, read-only dashboard access
- Small dbt project: staging (including `ribuan_rupiah` → rupiah) and
  `fct_bank_quarter_metrics`
- Streamlit page with KPI cards; ruff and pytest in GitHub Actions

**Done when**
- [x] The dashboard has a public URL and reads from gold
- [x] Every KPI matches the source `.xlsx` after unit conversion
- [x] The dashboard clearly shows which quarter the figures belong to
- [x] Rerunning the pipeline creates no duplicates

**Result (2026-12-28):** live at https://bprs-dashboard.streamlit.app with bank 620004.
It also shows 2024-Q4, loaded early to test the unit change. All 22 published figures were
compared with the source `.xlsx` files.

### Phase 2: Correct data
Scope: 3 banks, 2024-Q3 to 2025-Q2 (covers the unit change and a year boundary),
all 9 reports (8 parsed, `info_lainnya` stored raw)
- Account keys, all marts, data quality tests
- Check whether `laba_rugi` is cumulative; derive standalone quarters if so

**Done when**
- [x] All dbt tests pass, with a documented rounding tolerance
- [x] There is no ×1000 jump at Dec 2024
- [x] The dashboard shows a correct QoQ trend

**Result (2026-12-28):** done. An account that OJK renames gets a new `account_key`, so its
history splits in two (e.g. *Dana Investasi Non Profit Sharing* became *Simpanan Mudarabah*
in 2024-Q4). Key metrics are not affected, because they match both names.

### Phase 3: Planner and full history
- DynamoDB state, planner, retry rules, recheck of recent quarters
- Backfill 620004 first; add the other two banks only after it passes

**Done when**
- [x] 620004: every eligible quarter since 2020-Q1 is loaded or has a recorded reason,
      and all dbt tests pass
- [x] The same is true for the other two banks
- [x] An interrupted backfill resumes without repeating loaded work
- [x] The dashboard shows the full history with YoY growth

**Result (2026-12-28):** 79 of 81 bank-quarters are loaded. The other two are recorded for
620006: 2026-Q2 is `partial` and 2026-Q3 is `no_data`; both are retried weekly. `bprs plan`
shows what is due and `bprs run` loads it, started by hand on a laptop. Total assets, net
profit and published ratios were compared with the source `.xlsx` files: 675 figures, no
differences.

### Phase 4: Airflow (local Docker)
Scope: the two DAGs of §4.3 in Docker Compose on the laptop, against AWS dev, started by
hand. Docker uses the laptop's internet connection, so OJK answers.

**Steps**, each shown working before the next one starts:
1. **Check the unknowns** with a small container: does OJK answer, does the AWS login keep
   working after its keys are renewed (every 15 minutes), is there enough memory?
   *Done 2026-12-28: yes to all. An empty Airflow uses about 0.9 GB of Docker's 3.8 GB.*
2. **Start an empty Airflow 3.4** and open its web page. Postgres, API server, scheduler
   and DAG processor; no example DAGs, page only reachable from the laptop.
   *Done 2026-12-28: `docker compose up -d --build`, about 0.7 GB in total when idle.*
3. **`bprs_transform`**, the shorter one, including `built_from` in the state table.
   *Done 2026-12-28: one run built gold from Airflow, the next found nothing to do.*
4. **`bprs_extract`**, including the stop after 3 failures.
   *Done 2026-12-28: ran with nothing due; the stop was tested with made-up failures.
   Loading real files is part of step 5.*
5. **Break it on purpose** and check every "Done when" item in a separate `test`
   environment (own DynamoDB table and S3 folder). It uses copies of files we already have,
   so OJK gets no extra requests. Deleted afterwards.

**How it fits together**
- One image: slim Airflow with the `bprs` package, and dbt in its own virtual environment,
  because both need many packages whose versions could conflict. dbt uses Python 3.12 there,
  because one of its packages (`mmh3`) is not ready-made for 3.13.
- The AWS login folder (`~/.aws`) is shared with the containers, so no access key is created.
  The containers can then do everything the login can; Phase 5 uses a limited role instead.
  `aws login` has to be repeated when the login ends, so Phase 4 has no daily schedule.
- The laptop has 8 GB of memory and Airflow recommends 4 GB for Docker. Unneeded parts are
  left out, and Airflow is stopped when it is not used. `bprs run` and `dbt build` keep
  working without it.

**Done when**
- [x] The DAGs run end to end against AWS dev
- [x] Success, failure and nothing-due runs all reach the final task
- [x] A failed task, including a single failed unit, still marks the whole run as failed
- [x] After a failed dbt build, the next run builds again even if no unit is due
- [x] A run killed midway repeats only the units that were in progress

**Result (2026-12-28):** the last four items were checked with 6 bank-quarters in a separate
test environment, without contacting OJK. When the scheduler was killed during a load and
started again, Airflow finished the same run by itself after about 5 minutes and repeated
only the interrupted unit. The first item was checked against dev with four real units and
temporary settings that made them due: two rechecks downloaded all reports again and found
no changes, and for 620006 OJK still has no 2026-Q3 reports and no 2026-Q2 `kualitas_aset`.

### Phase 5: Production with GitHub Actions
Scope: the laptop only downloads. GitHub builds and tests gold every day, reminds us when
reports are due, and an alarm on AWS watches GitHub. No server.

**Steps**, each shown working before the next one starts:
1. **Move the Terraform state to S3**, so that it survives a lost laptop.
   *Done 2026-12-28: `terraform/dev.tfstate` in the data bucket, with old versions kept.*
2. **Give GitHub access to AWS** through OIDC, with the limited role of §7.2. Prove both
   sides: it can read silver, and it cannot write there.
   *Done 2026-12-28: the job `AWS access` can be run again at any time to check this.*
3. **Daily build**: if silver or `dbt/` has changed, build and test in `bprs_test_gold`, then
   build `bprs_dev_gold`. `built_with` records the version of the `dbt/` folder and, since
   2026-12-31, the bank list.
   `bprs_extract` stops starting `bprs_transform`. A retry that finds nothing new should no
   longer count as a change of silver.
   *Done 2026-12-28: runs daily at 01:17 UTC. A build of both databases takes 2 minutes.*
4. **Reminder**: a GitHub issue when a new quarter is due, or when a retry or recheck has
   been waiting for 7 days. One issue at a time; it closes by itself.
   *Done 2026-12-28: opened, updated and closed a test issue. It can be tried out with a
   pretend date (Actions → Checks and build → Run workflow).*
5. **Alarm**: the job sends a heartbeat to CloudWatch; about 5 days without one send an email.
   The email address is entered in the AWS console, not in the code, because the repository
   is public.
   *Done 2026-12-28: alarm and test emails work. Since 2026-12-29 only scheduled runs send the
   heartbeat, because runs after a push would hide that the schedule has stopped.
   Tested the same day with a temporary alarm of 3 periods of one hour: the email came
   after 5 hours, because CloudWatch looks further back than the 3 periods and reacts only
   when all of that time is empty. For the real alarm that means about 5 days.*
6. **Break it on purpose**, then let it run for 7 days.
   *Broken on purpose 2026-12-28: a failing dbt test stopped the build in the test database,
   and the live tables stayed the same.*
   *The first scheduled run, on 2026-12-29, came 7 hours late and failed: two tests were too
   strict for the data of the new banks. The live tables stayed the same, and the tests were
   corrected the same day. The 7 days therefore count from 2026-12-30.*

**Done when**
- [ ] The daily job has run unattended for 7 days
- [x] A dbt change pushed to `main` goes live by itself, and a broken one does not reach the
      live tables
- [x] A forced failure sends an email
- [x] A due report opens a reminder, which closes after the report is loaded
- [x] A missing heartbeat sends an email
- [x] GitHub stores no AWS key

**Possible later:** run Airflow with `bprs_transform` on a small EC2 server, started and
stopped every day. It would take over step 3; everything else stays the same.

### Phase 6: More banks and documentation
Scope: about 20 banks, a ranking among banks of similar size, and a README that a stranger
can follow. Loading stays on the laptop, building stays on GitHub.

**Steps**, each shown working before the next one starts:
1. **Add one bank as a trial**, to see what a new bank breaks before adding many.
   *Done 2026-12-28: 620005 Riyal Irsyadi, 27 quarters in 33 minutes, no differences from the
   Excel files. It showed that more ratios need a check, see "Doubtful ratios" below.*
2. **Measure the size of every bank**: one balance sheet (2026-Q2) for each of the 198 banks in
   OJK's list. About 30 minutes, once, one request at a time. The result is a small file in the
   repository with code, name, total assets, and whether a report exists.
   *Done 2026-12-29: [bank_sizes.csv](bank_sizes.csv). 174 banks have a report, 24 do not.*
3. **Choose the banks** from that file: the size limits first, then the banks, with at least
   6 per size group.
   *Done 2026-12-29: 21 banks, see "Which banks".*
4. **Load their history** in portions of 30 bank-quarters per run. One bank takes about
   30 minutes, so 17 banks take about 9 hours, spread over several days.
   *Done 2026-12-29: all 21 banks, loaded with `bprs run`.*
5. **Checks and ranking in dbt**: doubtful ratios first, then the size group in
   `dim_bank` and the ranks in `fct_bank_quarter_metrics`, all with tests.
   *Done 2026-12-29.*
6. **Dashboard**: the bank's ranks, and a table of its group in the same quarter.
   *Done 2026-12-29.*
7. **README and architecture diagram.**
   *Done 2026-12-29, before steps 5 and 6. Both add something to it.*

**Which banks**

| Group | Total assets | Banks in Indonesia (2026-Q2) | Chosen |
|---|---|---|---|
| Small | under Rp 75 bn | 86 | Hasanah Mandiri, Daarul Hayat, Niaga Madani, Insan Mulia, Alwadiah, Gala Mitra Abadi, Central Syariah Utama |
| Medium | Rp 75 bn to under 200 bn | 53 | Amanah Rabbaniah, Riyal Irsyadi, Fitrah, Mitra Amal Mulia, Botani Bina Rahmah, Harum Hikmahnugraha, Cilegon Mandiri |
| Large | Rp 200 bn or more | 35 | Amanah Ummah, Kotabumi, Bogor Tegar Beriman, Bangun Drajat Warga, Suriyah, Almasoem, Patriot Bekasi |

- The 17 new banks are spread evenly by size, without looking at their results. Left out are
  banks close to a limit, under Rp 25 bn or over Rp 720 bn.
- A bank needs a report for 2026-Q2 and for 2020-Q1, so that it can be compared over the whole
  period.
- OJK's list also contains banks that no longer exist, and the site only answers "not
  available" for them. Two examples: 620003 Hareukat lost its licence in October 2019, and
  620001 Berkah Amal Salman was merged into Al Salaam Amal Salman (probably 620101) in 2014,
  according to a university study.
- Because closed banks are missing, the figures describe banks that survived, not all BPRS.
  The dashboard and the README say so.
- Botani Bina Rahmah was medium in 2026-Q2, but fell to Rp 66 bn in 2026-Q3 after a loss of
  Rp 46 bn. It therefore counts as small: 8 small, 6 medium and 7 large banks.
- 10 more banks were added on 2026-12-31, chosen in the same way: Fajar Sejahtera Bali,
  Margirizki Bahagia, Puduarta Insani, Harta Insan Karimah Jawa Tengah, Amanah Insani, Sarana
  Prima Mandiri, Amanah Sejahtera, Amanah Bangsa, Barokah Dana Sejahtera and Harta Insan Karimah
  Cibitung. In their latest quarter, the 31 banks are 12 small, 10 medium and 9 large.

**How banks are compared**
- The size group follows from total assets in the bank's latest quarter: small, medium or
  large. The limits are fixed amounts in rupiah, chosen in step 3 and kept in a dbt seed.
- A bank keeps its latest group for all earlier quarters. Otherwise it could change group, and
  its rank would jump although nothing happened to its business.
- Ranked are ROA (higher is better), BOPO and NPF gross (lower is better). FDR, KPMM and cash
  ratio are shown next to the group's median but not ranked, because more is not always better.
- Ranked is **our own calculation**, not the published ratio. The banks do not use the same
  formula: some count ROA from January, some scale it up to a year, some use the last 12 months.
  Compared with ranking the published values, about half of the ROA and BOPO ranks change,
  mostly by one place.
    - ROA: profit before tax of the last 12 months ÷ average total assets of four quarters.
    - BOPO: (operating costs + customers' share of the profit) ÷ operating income, last 12 months.
    - NPF gross: as in the trend chart.
- ROA and BOPO therefore have no rank for the first three quarters of 2020.
- A mistake in a published ratio does not change a rank, so a doubtful ratio keeps its rank.
- A rank is shown only when at least 5 banks of the group have a value for that quarter, and
  always with the number of banks: "3rd of 7". It is a rank among the banks we cover, not among
  all BPRS.
- A rank says nothing about the reason. Daarul Hayat is first of the small banks for ROA in
  2026-Q3, because about Rp 9.8 bn of other income in one quarter lifts its 12-month profit,
  while 83% of its financing is problematic. The dashboard shows the three ranks together.

**Doubtful ratios**

Every ratio is shown as published. A quarter gets a warning in these cases (built 2026-12-29,
80 of 566 quarters, most of them from five banks; the table shows these. With 31 banks it is
118 of 836):

| Ratio | Doubtful when | Quarters | Example |
|---|---|---|---|
| NPF | published NPF gross is more than 1 point from our calculation, NPF net is above gross, or an NPF is outside 0–100% | 25 | 965% at 620080 in 2024-Q4 |
| ROA | more than 2 points outside the results of all usual formulas, or exactly 0 although none is within 0.5 points of 0 | 29 | 97.55% at 620027 in 2024-Q4, the same number as its FDR |
| BOPO | more than 20 points outside the results of all usual formulas, or not above 0 | 45 | 6.23% at 620005 in 2023-Q3, where the reports give about 92% |
| KPMM | exactly 0 although the balance sheet shows capital | 3 | 620063 in 2020-Q1 |
| FDR | under 5% although the bank has financing | 5 | 1.30% at 620029 in 2020-Q4 |

Two ideas from the first plan were dropped after looking at the data:
- *ROA is positive although the bank made a loss.* At least 13 of these 26 cases are correct,
  because the last 12 months were positive.
- *KPMM jumps for a single quarter.* Capital can really change that fast.

Operating costs are derived from the profit, not taken from the published total: at 620177 that
total is up to Rp 10 bn too low since 2025-Q3, while the single cost lines fit the profit.

**What more banks change elsewhere**
- Rechecks: 21 banks × 4 quarters every month would be about 1 h 40 min of downloading, so only
  the latest 2 quarters are rechecked (about 50 min). *Done 2026-12-29.*
- The dbt test for empty values of our own NPF gross allows 5% of all quarters instead of 5
  quarters. *Done 2026-12-29.*
- The reminder shortens only names that contain "Syariah". All 21 banks have such a name; a
  bank registered as "PT BPRS …" would appear with its full name, which is harmless.

**Done when**
- [x] About 20 banks are loaded, and a sample of their figures matches the Excel files
- [x] The dashboard shows a peer ranking of banks of similar size, following the rules above
- [x] Known mistakes such as the BOPO of 620005 in 2023-Q3 have a warning and do not affect
      a rank
- [x] The README links the live dashboard and explains the main trade-offs
- [x] The README contains an architecture diagram and names the limits of the data

**Result (2026-12-29):** 565 of 567 bank-quarters are loaded; the other two are those of 620006
from Phase 3. 4,779 figures in the live tables were compared with the source `.xlsx` files, no
differences. The ranks and warnings were calculated a second time outside dbt, with the same
result.

**10 more banks (2026-12-31):** 835 of 837 bank-quarters are loaded. 2,278 figures of the new
banks were compared with the source `.xlsx` files, no differences. The ratio report of 620115 for
2022-Q4 ends before FDR and cash ratio, so both are shown as "Not available". Known gap: an NPF
net above our own NPF gross is not marked when no gross was published (620127 in 2020-Q1).

---

## 11. Risks and open questions

| Risk / question | Mitigation |
|---|---|
| OJK does not answer AWS (confirmed in Phase 0) | Extraction runs on a laptop; the planner catches up on days it was off |
| OJK changes the template or labels | Label-pattern seed + "exactly one match" tests surface it immediately; bronze lets us re-parse |
| Wrong bank name returns nothing silently | One report is downloaded with `bprs fetch` before a bank is added; the parser compares bank code and quarter in the header |
| Banks correct reports after publication | Monthly recheck of the latest 2 quarters; older corrections are not detected |
| Bad data reaches the dashboard before a test on the final table fails | dbt builds and tests everything in a test database first |
| GitHub delays or drops a scheduled job | Harmless for quarterly data: the next day does the same work |
| GitHub switches the schedule off after 60 days without activity | CloudWatch alarm outside GitHub; it is switched on again with one click |
| Nobody reacts to a reminder | The issue stays open; the planner catches up whenever loading starts |
| No spend limit on the AWS account | Budget emails at $5 and $10 across all accounts, before credits; they warn but do not stop spending |

---

## 12. Decision log

| # | Decision | Alternatives considered | Reason |
|---|---|---|---|
| 1 | Separate repo; keep the desktop tool unchanged | Subfolder in the old repo | Cleaner portfolio piece, independent lifecycle |
| 2 | Start at 2020-Q1 | Full history from 2017 | Single template (BPS-901), simpler parser |
| 3 | Up to 30 bank-quarters per run | One quarter per day; full backfill in one run | Still polite to OJK; 3-run backfill for the starting banks |
| 4 | State-driven planner | Date-based catchup in Airflow | Self-healing after failures; new banks backfill automatically |
| 5 | Airflow 3 on self-managed EC2 | MWAA, GitHub Actions cron | Industry-standard orchestrator without the managed-service cost. A cron job could handle this volume; Airflow is also chosen to demonstrate it. *Replaced by 26* |
| 6 | S3 + Glue + Athena as the warehouse | Postgres (EC2/RDS), DuckDB | Serverless, near-zero cost, strong AWS DE skill set. DuckDB could handle this volume; the AWS stack is also chosen to demonstrate it |
| 7 | DynamoDB for pipeline state | Postgres table, S3 manifest | No warehouse database to host; near-zero cost |
| 8 | Store values as reported; normalise units in dbt | Normalise in the scraper | Bronze/silver stay faithful to the source; logic is visible and tested in SQL |
| 9 | Streamlit dashboard | Metabase, QuickSight | Code-first, free hosting, shows engineering skill |
| 10 | Terraform + GitHub OIDC; one read-only dashboard key | Console clicks, access keys everywhere | Reproducible; the single exception is documented (§7.2) |
| 11 | Hash cell values, not files (confirmed, §2.3) | File sha256 | Exported `.xlsx` files may contain timestamps, causing false changes |
| 12 | Vertical slices with an early live dashboard | Building layer by layer | Proves the whole path early; always something to show |
| 13 | Health check in a Lambda outside the instance | dbt freshness test, Airflow alert only | Still works when the instance never starts or dbt is skipped. *Replaced by 27* |
| 14 | Instance pulls the released version at boot | SSM command from CI | The instance is off most of the day, so CI cannot reach it. *Replaced by 26* |
| 15 | `watcher` task decides the run result | Rely on the final task's status | Later tasks run after failures by design, so their success would hide a failed unit |
| 16 | dbt runs when silver is newer than the last successful build | Run only if a unit changed in this run; run every day | A failed build is retried automatically, and idle days still cost nothing |
| 17 | Write state per unit | One state update at the end of the run | An interrupted run keeps its finished work, and OJK is not asked for it again |
| 18 | Extract on a laptop, upload to S3 | Another AWS region, a proxy | OJK answers neither Stockholm nor Jakarta; its block is respected, not bypassed |
| 19 | AWS region `eu-north-1` (Stockholm) | `ap-southeast-3` (Jakarta) | Region assigned to the account; Jakarta has no advantage once extraction is off AWS |
| 20 | Gold tables use Iceberg | Hive tables | The Athena workgroup forces its own output location, so Hive tables would land in the results bucket, which is emptied after 14 days |
| 21 | Show OJK's published FDR, not our own | Calculate it from deposits and financing | Our sums give a different ratio (about 77% against 71.96% for 2024-Q4), so OJK defines it differently |
| 22 | Show doubtful ratios as published, with a warning | Correct them silently, hide them | The source stays visible. Marked are values that are impossible or far from everything the bank's other reports give; smaller mistakes are not detected |
| 23 | Leave our NPF gross empty when the asset quality report covers less than 90% of financing | Calculate it anyway | An incomplete report gives a wrong figure (11% instead of 45%) and a false warning. Complete reports cover 93–100% |
| 24 | Two DAGs that meet in S3 and DynamoDB | One DAG; laptop hands over raw files and AWS parses them | Each half can run where it must, and either can be off. Parsing takes seconds and must succeed before a file is replaced, so moving it to AWS adds a step without a benefit |
| 25 | Planner retries failed units, not Airflow | Airflow task retries | Two retry systems would multiply the requests to OJK |
| 26 | Laptop + GitHub Actions, no server for now | Airflow on EC2, everything on the laptop | A server could only run dbt, about 1.5 minutes per build, for about $3 per month and much more maintenance. The laptop alone would remind nobody. The DAGs stay, so a server can be added later |
| 27 | CloudWatch alarm on a missing heartbeat | Lambda health check, GitHub only | Works without any code of our own, and also when GitHub stops running the job |
| 28 | One data environment, dbt changes tested in `bprs_test_gold` | Separate `prod` copy of all data | Protects the dashboard from a bad build with far less to maintain |
| 29 | `terraform apply` by hand | From GitHub after a merge | It would need very broad rights in a public repository, for changes that are rare |
| 30 | Fixed size limits in rupiah, group of the latest quarter for all quarters | Equal thirds; a new group every quarter | A bank's group does not change because another bank was added, and its rank does not jump when it crosses a limit |
| 31 | Rank only ROA, BOPO and NPF gross | Rank all ratios | For the others, more is not always better: a very high KPMM or FDR can also be a bad sign |
| 32 | Rank by our own 12-month calculation | Rank the published ratios | Banks use different formulas, so published values cannot be compared fairly; an own formula is the same for all and is not changed by typing mistakes |
| 33 | Recheck the latest 2 quarters | 4 quarters, all quarters | Halves the monthly downloading for 21 banks to about 50 minutes, but corrections to older reports are missed |
| 34 | A published ratio may be missing at up to 10% of the banks in a quarter | Every bank must have every ratio; a list of known gaps | One incomplete report at OJK would stop all updates. A line that OJK renames is missing at all banks and is still caught |
