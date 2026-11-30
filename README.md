# Retail Sales Performance Pipeline

**AWS S3 → Snowflake (Snowpark Python) → Streamlit in Snowflake**

An end-to-end pipeline that lands retail sales data in S3, then loads, validates, and transforms it inside Snowflake with Snowpark Python, builds analytics tables, and serves an interactive dashboard with Streamlit in Snowflake. All transformation runs in Snowflake, no data is pulled out to a laptop, and no BI tool is involved.

Built for the Data Engineering Academy *Retail Sales Performance Analysis* project.

![Dashboard overview](docs/screenshots/dashboard_overview.png)

```mermaid
flowchart LR
  A[sales.csv] --> B[AWS S3<br/>retail_sales/raw/]
  B -->|storage integration<br/>+ external stage| C[RAW.RAW_SALES<br/>all text + lineage]
  C -->|validate: try_cast,<br/>reject reasons| D[RAW.REJECTED_SALES]
  C -->|validate + transform| E[CURATED.CURATED_SALES<br/>typed, derived columns,<br/>partial-month flag]
  E -->|build_metrics| F[ANALYTICS<br/>6 metric tables]
  F --> G[Streamlit in Snowflake<br/>dashboard]
  subgraph Snowpark["Snowpark Python (main.py)"]
    C
    D
    E
    F
  end
```

## Problem

A retailer wants to know which products, regions and months drive revenue, so it can plan inventory, time promotions and target regions. The answers need to come from a repeatable pipeline, not a one-off spreadsheet: data lands in cloud storage, every transformation runs where the data lives, and the dashboard only reads finished, checked numbers.

## Data

| Source | Rows | Range | Columns |
|---|---|---|---|
| `sales.csv` (synthetic, provided by DEA) | 100 (one per day) | 2023-01-01 to 2023-04-10 | date, product, region, units_sold, unit_price, sales |

Profiling (queried directly on the S3 stage before loading, see `snowflake/checks.sql`) found no nulls, no unparseable values, no non-positive units, and `sales = units_sold × unit_price` on every row. The gaps are against the spec, not the data:

- `transaction_id`, `category` and `sales_rep` are listed in the spec but absent from the file (marked not required)
- **April has only 10 days of data**, so raw monthly totals would show a false drop. The pipeline flags partial months and reports average daily revenue alongside totals.

## How it works

1. **Storage (AWS S3).** The file sits in `s3://<bucket>/retail_sales/raw/`. Snowflake reads it through a **storage integration**: it assumes a read-only IAM role, so no AWS keys are stored anywhere.
2. **Load** (`pipeline/load.py`). Snowpark reads the staged CSV with an explicit schema and writes `RAW.RAW_SALES`. Every column lands as **text**, plus `SOURCE_FILE` and `LOADED_AT` lineage columns. The load overwrites, so re-runs never duplicate rows.
3. **Validate** (`pipeline/validate.py`). Each column is converted with `try_cast` (bad values become NULL instead of crashing the job), and each row gets a `REJECT_REASON` (bad date, unknown region, non-positive units, sales mismatch, and so on). Rejected rows go to `RAW.REJECTED_SALES` with their original text. If more than 5% of rows fail, the pipeline stops rather than publish suspect numbers.
4. **Transform** (`pipeline/transform.py`). Adds `TOTAL_SALES`, year, month, `YEAR_MONTH`, and a partial-month flag computed by comparing the days present in each month with the days in that month. Writes `CURATED.CURATED_SALES`.
5. **Metrics** (`pipeline/metrics.py`). Builds six tables in `ANALYTICS`, one per business question, using group-bys and window functions (rank, share of total, month-over-month change). Each metric is a small function registered in a `METRICS` dictionary, so adding one means writing one function.
6. **Dashboard** (`dashboard/streamlit_app.py`). A Streamlit in Snowflake app reads the analytics tables. It does no calculations of its own.

`main.py` runs steps 2 to 5 in order with logging. Every failure raises a stage-specific exception (`LoadError`, `ValidationError`, ...), and the script exits with code 0 or 1 so a scheduler can tell whether a run passed.

## Data model

| Table | Grain | Answers |
|---|---|---|
| `RAW.RAW_SALES` | file row | As-is copy of the source |
| `RAW.REJECTED_SALES` | rejected row | What failed validation and why |
| `CURATED.CURATED_SALES` | day | Typed, enriched sales |
| `ANALYTICS.PRODUCT_LEADERBOARD` | product | 5.1 Which products earn the most (share %, rank) |
| `ANALYTICS.REGIONAL_SALES` | region | 5.2 How regions compare (share %, rank) |
| `ANALYTICS.MONTHLY_TREND` | month | 5.3 Monthly trend, with average daily revenue and MoM change |
| `ANALYTICS.UNITS_VS_REVENUE` | product | 5.4 Does volume translate to revenue? |
| `ANALYTICS.AOV` | overall / region / product | 5.5 Revenue per unit sold |
| `ANALYTICS.REGION_PRODUCT_SALES` | region × product | Product mix within each region |

## Dashboard

Three sections answer the spec's three questions:

| Section | Charts |
|---|---|
| Which products bring the most revenue? | Revenue bar, share donut, units-vs-revenue table |
| Are there seasonal patterns? | Monthly area chart (April labeled partial), toggle between total and average daily revenue |
| Which regions perform best? | Horizontal revenue bar, stacked product mix, revenue per unit by region |

![Monthly trends](docs/screenshots/dashboard_monthly.png)
![Regions](docs/screenshots/dashboard_regions.png)

## Key results

Total revenue **$52,725.07** on **1,010 units**; overall revenue per unit **$52.20**. Totals reconcile exactly across the product, region and month tables.

- **Product C leads with 44.3% of revenue**, then B (33.0%) and A (22.7%). The units ranking matches the revenue ranking, so here volume does translate into revenue. Product A has the lowest average price ($47.50 per unit).
- **Volume and revenue split apart at the region level.** West sells the most units (270) but North earns the most revenue ($15,441), because North has the highest revenue per unit ($63.03). East is lowest on both revenue and revenue per unit.
- **The partial month changes the story.** April's total ($6,070) looks like a collapse, but on average daily revenue April is up **38.4%** on March. Without the partial-month flag, the trend chart would mislead.

These are findings from 100 synthetic rows: they show the method, not real business conclusions.

## Tech stack and why

| Choice | Why |
|---|---|
| **AWS S3** | Cheap, durable storage kept separate from compute |
| **Storage integration + IAM role** | Snowflake assumes a read-only role, so no AWS keys exist in code or config. The external ID is pinned, so recreating the integration can't silently break the trust relationship. |
| **Snowpark Python** | Transformation logic is written in Python but runs inside Snowflake next to the data. Nothing is pulled to a laptop. Snowpark DataFrames are lazy, so each step compiles to SQL that runs only when results are needed. |
| **All-text RAW layer** | A bad value in a future file can't break the load. Typing happens in validation, where failures are counted, explained and kept. |
| **Rejects table + reject-rate limit** | Bad rows are kept for inspection instead of silently dropped, and the pipeline refuses to publish if too many fail |
| **Precomputed ANALYTICS tables** | Business logic lives in one tested place, and the dashboard only reads finished numbers |
| **Key-pair auth + `connections.toml`** | No passwords in code or in the repo |
| **Streamlit in Snowflake (warehouse runtime)** | The spec rules out BI tools. The app runs inside Snowflake's security boundary with no separate hosting or credentials. The warehouse runtime reuses the existing warehouse; the container runtime suits shared, many-viewer apps but needs a compute pool. |

Python · Snowpark · SQL · AWS S3 · IAM · Snowflake · Streamlit · Altair · Git

## Repo layout

```
config.py                   object names and settings (tables, allowed regions, reject limit)
main.py                     runs load → validate → transform → metrics
pipeline/
  session.py                get_session(): Snowpark session from connections.toml
  load.py                   load_raw()
  validate.py               validate()
  transform.py              transform()
  metrics.py                build_metrics()
  exceptions.py             PipelineError and stage-specific errors
dashboard/streamlit_app.py  Streamlit in Snowflake app
snowflake/setup.sql         one-time setup: integration, warehouse, database, schemas, stage
snowflake/checks.sql        profiling queries and post-run checks
aws/                        IAM policy and trust policy templates
connections.toml.example    Snowflake connection template (no secrets)
test_connection.py          quick connection and stage check
docs/screenshots/           dashboard screenshots
```

## How to run

**One-time setup**

1. Create an S3 bucket, then upload `sales.csv` to `retail_sales/raw/`.
2. In AWS IAM, create the policy in `aws/s3_read_policy.json` and a role that uses it.
3. Run `snowflake/setup.sql` in Snowsight. It creates the storage integration, warehouse, database, schemas, file format and stage. Copy `STORAGE_AWS_IAM_USER_ARN` from `DESC INTEGRATION` into `aws/trust_policy.json`, then paste that JSON into the role's trust relationship.
4. Create a key pair and register the public key with your Snowflake user:
   ```bash
   mkdir -p ~/.snowflake/keys && cd ~/.snowflake/keys
   openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out rsa_key.p8 -nocrypt
   openssl rsa -in rsa_key.p8 -pubout -out rsa_key.pub
   chmod 600 rsa_key.p8
   ```
   ```sql
   ALTER USER <your_user> SET RSA_PUBLIC_KEY='<rsa_key.pub contents, one line, no header lines>';
   ```
5. Copy `connections.toml.example` to `~/.snowflake/connections.toml`, fill it in, and run `chmod 600` on it.

**Run the pipeline**

```bash
git clone https://github.com/jlredding/retail_sales_pipeline.git
cd retail_sales_pipeline
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python test_connection.py      # should list sales.csv on the stage
python main.py
```

Then run the post-run checks in `snowflake/checks.sql`. The revenue totals should match across all tables.

**Deploy the dashboard**

In Snowsight, go to **Projects → Streamlit → + Streamlit App**. Choose location `RETAIL_SALES.APPS`, select **Run on warehouse** with `RETAIL_WH`, paste in `dashboard/streamlit_app.py`, and click **Run**.

## What I learned

- **Cloud permissions are a sequence, not a setting.** The S3 integration only works when the IAM trust policy names Snowflake's user ARN *and* the external ID, and those exist only after the integration is created. Pinning my own external ID removed the classic "recreated the integration, broke the trust policy" failure.
- **Land raw data as text.** Typing in a validation step with `try_cast` means bad values get counted and explained instead of crashing the load.
- **Reconcile totals.** Every analytics table adds back to the same grand total, which is a quick proof that no aggregation dropped or double-counted rows.
- **Watch for partial periods.** One flag and a per-day average turned a misleading April "drop" into an accurate rebound.
- **Lazy DataFrames need care.** Snowpark builds a plan and runs it only on an action, so I used `cache_result()` in validation to avoid recomputing the same casts for every count.

**Next steps:** schedule the pipeline with a Snowflake Task (or register `main` as a stored procedure), process only new files with incremental loads, and add the spec's optional `category` and `sales_rep` dimensions when the source provides them.

## Contact

Jonathan Redding · San Antonio, TX · [LinkedIn](https://www.linkedin.com/in/jonathan-r-705136b9) · [GitHub](https://github.com/jlredding)
