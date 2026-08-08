# End-to-End Teaching Guide: Airflow S3 to Snowflake ETL Project

This document is written for teaching students. It explains what Apache Airflow is, how this project works from start to finish, what each important file means, and how the DAG code works line by line.

## 1. What Students Are Building

Students are building a real data engineering pipeline:

```text
Amazon S3 CSV file
        |
        v
Apache Airflow DAG
        |
        v
Extract task: download CSV using boto3
        |
        v
Transform task: clean CSV using Pandas
        |
        v
Load task: insert cleaned data into Snowflake
```

The final result is a Snowflake staging table that contains cleaned CSV data.

## 2. What Is Apache Airflow?

Apache Airflow is an orchestration tool.

Orchestration means controlling the order, schedule, retries, logs, and status of tasks in a workflow.

Airflow does not replace Python, Pandas, AWS, or Snowflake. Airflow coordinates them.

In this project, Airflow answers these questions:

- When should the pipeline run?
- Which task should run first?
- What should happen if a task fails?
- Where can we see logs?
- Which task succeeded or failed?
- How can we manually trigger the pipeline?

## 3. Important Airflow Terms

### DAG

DAG means Directed Acyclic Graph.

In simple words, a DAG is a workflow.

Directed means tasks have a clear direction.

```text
extract -> transform -> load
```

Acyclic means the workflow cannot loop forever.

### Task

A task is one unit of work.

In this project:

- `extract_from_s3` is one task.
- `transform_csv` is one task.
- `load_to_snowflake` is one task.

### Operator

An operator tells Airflow what type of task to run.

This project uses `PythonOperator`, which runs a Python function as an Airflow task.

### Scheduler

The scheduler watches DAG files and decides when tasks should run.

### Webserver

The webserver gives the Airflow UI at:

```text
http://localhost:8080
```

### Metadata Database

Airflow stores DAG run history, task status, users, and logs metadata in a database.

In this project, Postgres is used as the Airflow metadata database.

## 4. Project Flow For Students

Teach the project in this order:

1. Explain the business problem: CSV data is sitting in S3 and must be loaded into Snowflake.
2. Explain ETL: Extract, Transform, Load.
3. Explain Airflow DAGs and tasks.
4. Explain Docker and why it avoids local installation problems.
5. Explain `.env` and why secrets should not be hardcoded.
6. Start the Dockerized Airflow environment.
7. Open the Airflow UI.
8. Trigger the DAG.
9. Read task logs.
10. Verify rows in Snowflake.

## 5. Files Used In This Project

These are the important files to teach:

```text
dags/s3_to_snowflake_etl.py
docker-compose.yaml
Dockerfile
requirements.txt
.env.example
.env
include/sql/snowflake_setup.sql
TEACHING_GUIDE.md
```

These files are support files and usually do not need deep teaching:

```text
.gitignore
.dockerignore
logs/.gitkeep
```

They are useful for Git, Docker, or empty folder tracking, but they are not core to the ETL logic.

## 6. Folder Structure Meaning

```text
.
├── dags/
│   └── s3_to_snowflake_etl.py
├── include/
│   └── sql/
│       └── snowflake_setup.sql
├── logs/
├── .env
├── .env.example
├── Dockerfile
├── docker-compose.yaml
├── requirements.txt
└── TEACHING_GUIDE.md
```

### `dags/`

Airflow scans this folder for DAG files.

Any Python file inside this folder can define an Airflow DAG.

### `include/sql/`

This folder stores SQL scripts used by the project.

In this project, it contains an example Snowflake table creation script.

### `logs/`

Airflow writes task logs here.

When a task succeeds or fails, students can inspect this folder or use the Airflow UI logs.

## 7. File-by-File Explanation

## 7.1 `dags/s3_to_snowflake_etl.py`

This is the most important file.

It defines the Airflow DAG and the ETL tasks.

High-level responsibilities:

- Read configuration from environment variables.
- Download CSV from S3.
- Clean column names.
- Replace null values with `0`.
- Connect to Snowflake.
- Create staging table if needed.
- Load data into Snowflake.
- Add retries, schedule, logs, and task order.

## 7.2 `docker-compose.yaml`

This file starts the complete local Airflow environment.

It creates:

- Postgres metadata database.
- Airflow initializer.
- Airflow webserver.
- Airflow scheduler.

Students should understand that Docker Compose runs multiple containers together.

## 7.3 `Dockerfile`

This file builds a custom Airflow image.

The base image already contains Airflow.

The project adds extra Python libraries from `requirements.txt`.

## 7.4 `requirements.txt`

This file lists Python libraries needed by the DAG.

This project uses:

- `boto3` for Amazon S3.
- `pandas` for CSV transformation.
- `snowflake-connector-python[pandas]` for Snowflake loading.

## 7.5 `.env.example`

This file is a template.

It shows students which environment variables are required.

Do not put real secrets in `.env.example` when sharing code publicly.

## 7.6 `.env`

This file contains real values.

It is used locally by Docker Compose.

It should not be committed to Git because it contains secrets.

## 7.7 `include/sql/snowflake_setup.sql`

This is the full Snowflake setup SQL file used before running the Airflow pipeline.

It shows how to manually create database, schema, and table in Snowflake.

The DAG can create the staging table automatically, but the database and schema must already exist.

## 8. End-to-End Setup Steps

Use these commands one by one when teaching students. This makes the full pipeline visible from setup to Snowflake verification.

## Step 1: Open Project In VS Code

Open this folder:

```text
/Users/admin/Desktop/End_to_End Pipeline
```

## Step 2: Create `.env`

Run:

```bash
cp .env.example .env
```

Then edit `.env` and fill in real AWS and Snowflake values.

Why this command is needed:

- `.env.example` is only a template.
- `.env` stores the real local values used by Docker Compose and the Airflow DAG.
- The DAG reads AWS and Snowflake details from environment variables.

## Step 3: Run Snowflake Setup SQL

Open this file in Snowflake and run it:

```text
include/sql/snowflake_setup.sql
```

Why this step is needed:

- It creates the Snowflake warehouse.
- It creates the Snowflake database.
- It creates the Snowflake schema.
- It creates the staging table.
- It verifies the setup with `SHOW`, `DESC`, and `SELECT` statements.

## Step 4: Validate Docker Compose File

Run:

```bash
docker compose --env-file .env config
```

What this command does:

- Reads `docker-compose.yaml`.
- Reads `.env`.
- Checks whether Docker Compose syntax is valid.
- Prints the final combined Docker configuration.

If this command fails, fix `docker-compose.yaml` or `.env` before continuing.

## Step 5: Build Docker Images

Run:

```bash
docker compose build
```

This builds the custom Airflow image using the `Dockerfile`.

What this command does:

- Reads the `Dockerfile`.
- Starts from the official Airflow image.
- Copies `requirements.txt`.
- Installs `boto3`, `pandas`, and the Snowflake connector.

## Step 6: Initialize Airflow

Run:

```bash
docker compose up airflow-init
```

This creates Airflow metadata tables and the admin user.

What this command does:

- Starts Postgres if it is not already running.
- Runs Airflow database migrations.
- Creates the Airflow admin user.
- Exits after initialization.

## Step 7: Start Airflow Services

Run:

```bash
docker compose up -d airflow-webserver airflow-scheduler
```

What this command does:

- Starts the Airflow webserver in the background.
- Starts the Airflow scheduler in the background.
- Keeps Postgres running as the metadata database.

## Step 8: Check Running Containers

Run:

```bash
docker compose ps
```

What this command does:

- Shows whether Postgres, webserver, and scheduler are running.
- Shows whether the Airflow webserver is healthy.
- Confirms that port `8080` is mapped for the UI.

## Step 9: Check DAG Import Errors

Run:

```bash
docker compose exec -T airflow-scheduler airflow dags list-import-errors
```

What this command does:

- Asks Airflow whether any DAG file failed to load.
- Helps catch Python syntax errors.
- Helps catch missing package errors.

Expected output:

```text
No data found
```

## Step 10: List DAGs

Run:

```bash
docker compose exec -T airflow-scheduler airflow dags list
```

What this command does:

- Lists DAGs loaded by Airflow.
- Confirms that `s3_to_snowflake_etl` is visible.

## Step 11: Open Airflow UI

Open:

```text
http://localhost:8080
```

Default local login from `.env.example`:

```text
Username: admin
Password: admin
```

## Step 12: Find The DAG

Look for:

```text
s3_to_snowflake_etl
```

## Step 13: Unpause The DAG

Run:

```bash
docker compose exec -T airflow-scheduler airflow dags unpause s3_to_snowflake_etl
```

What this command does:

- Changes the DAG from paused to active.
- Allows scheduled and manual runs.

You can also unpause it from the Airflow UI toggle.

## Step 14: Trigger The DAG

Run:

```bash
docker compose exec -T airflow-scheduler airflow dags trigger s3_to_snowflake_etl
```

What this command does:

- Starts one manual DAG run.
- Airflow will execute tasks in this order:

```text
extract_from_s3 -> transform_csv -> load_to_snowflake
```

In the UI, you can also click the play button.

## Step 15: Watch The DAG In Airflow UI

In the UI:

1. Open the DAG.
2. Click the latest DAG run.
3. Open Graph view.
4. Watch the task boxes turn green.
5. Open logs for each task.

## Step 16: Check Latest DAG Runs From Terminal

Run:

```bash
docker compose exec -T airflow-scheduler airflow dags list-runs -d s3_to_snowflake_etl --no-backfill
```

What this command does:

- Shows recent DAG runs.
- Shows whether each run is `queued`, `running`, `success`, or `failed`.

## Step 17: Check Task States For A Run

First copy the latest `run_id` from the previous command.

Then run:

```bash
docker compose exec -T airflow-scheduler airflow tasks states-for-dag-run s3_to_snowflake_etl "<RUN_ID>"
```

Example:

```bash
docker compose exec -T airflow-scheduler airflow tasks states-for-dag-run s3_to_snowflake_etl "manual__2026-05-10T14:52:13+00:00"
```

What this command does:

- Shows state of each task in that DAG run.
- Confirms extract, transform, and load completed successfully.

Expected task states:

```text
extract_from_s3   success
transform_csv     success
load_to_snowflake success
```

## Step 18: Read Local Log Highlights

Run:

```bash
rg -i "Downloaded|Raw CSV contains|Loaded|Marking task as SUCCESS|ERROR|Exception|failed" logs/dag_id=s3_to_snowflake_etl -g "*.log"
```

What this command does:

- Searches Airflow logs from the terminal.
- Shows useful success or failure lines.
- Helps students understand what happened in each task.

Useful successful log lines:

```text
Downloaded S3 file to /opt/airflow/tmp/raw_s3_data.csv
Raw CSV contains 8523 rows and 12 columns
Loaded 8523 rows into S3_CSV_STAGE using 1 chunks
Marking task as SUCCESS
```

## Step 19: Verify In Snowflake

Run this in Snowflake:

```sql
SELECT COUNT(*) FROM S3_CSV_STAGE;
```

What this command does:

- Confirms rows reached Snowflake.
- Proves the end-to-end pipeline worked.

## Step 20: Stop Containers After Class

Run:

```bash
docker compose down
```

What this command does:

- Stops Airflow webserver.
- Stops Airflow scheduler.
- Stops Postgres.
- Keeps the named Postgres volume.

If you want to delete Airflow metadata history also, run:

```bash
docker compose down -v
```

Use `down -v` carefully because it removes the Airflow metadata database volume.

## 9. DAG Code Line-by-Line Explanation

This section explains the main DAG file in teaching language.

### Lines 1-17: Imports

```python
"""Airflow DAG that extracts a CSV from Amazon S3, transforms it with Pandas, and loads it into Snowflake."""
```

Line 1 is a file docstring. It tells readers the purpose of the file.

```python
from __future__ import annotations
```

Line 3 enables modern Python type hint behavior.

```python
import logging
```

Line 5 imports logging so messages appear in Airflow task logs.

```python
import os
```

Line 6 imports `os` so Python can read environment variables from `.env`.

```python
import re
```

Line 7 imports regular expressions for cleaning column names and table names.

```python
from datetime import datetime, timedelta
```

Line 8 imports tools for DAG start date and retry delay.

```python
from pathlib import Path
```

Line 9 gives a clean way to work with file paths.

```python
from typing import Any
```

Line 10 is used for type hints in Airflow task context.

```python
import boto3
```

Line 12 imports AWS SDK for Python.

```python
import pandas as pd
```

Line 13 imports Pandas for CSV reading and transformation.

```python
import snowflake.connector
```

Line 14 imports the Snowflake connector.

```python
from airflow import DAG
```

Line 15 imports Airflow's `DAG` class.

```python
from airflow.operators.python import PythonOperator
```

Line 16 imports `PythonOperator`, which runs Python functions as tasks.

```python
from snowflake.connector.pandas_tools import write_pandas
```

Line 17 imports a helper that loads a Pandas DataFrame into Snowflake efficiently.

### Lines 19-23: Logger And File Paths

```python
LOGGER = logging.getLogger(__name__)
```

Creates a logger for this Python file.

```python
PROJECT_TMP_DIR = Path(os.getenv("PROJECT_TMP_DIR", "/opt/airflow/tmp"))
```

Reads the temporary folder from the environment. If it is not set, it uses `/opt/airflow/tmp`.

```python
RAW_FILE_PATH = PROJECT_TMP_DIR / "raw_s3_data.csv"
```

Defines where the downloaded S3 file will be saved.

```python
TRANSFORMED_FILE_PATH = PROJECT_TMP_DIR / "transformed_s3_data.csv"
```

Defines where the cleaned CSV file will be saved.

### Lines 26-33: `get_required_env`

```python
def get_required_env(name: str) -> str:
```

Defines a reusable function for reading required environment variables.

```python
value = os.getenv(name)
```

Reads the environment variable.

```python
if not value:
```

Checks if the value is missing.

```python
raise ValueError(...)
```

Stops the DAG with a clear error message.

```python
if value.lower().startswith("replace_with_"):
```

Detects whether a student forgot to replace a placeholder value.

```python
return value
```

Returns the valid value.

Teaching point: this is better than allowing the pipeline to fail later with a confusing AWS or Snowflake error.

### Lines 36-45: `clean_identifier`

This function cleans names for Snowflake.

Example:

```text
Order Amount -> ORDER_AMOUNT
Customer Name -> CUSTOMER_NAME
```

Important logic:

- `strip()` removes spaces at the beginning and end.
- `upper()` converts text to uppercase.
- `replace(" ", "_")` replaces spaces with underscores.
- `re.sub(r"[^A-Z0-9_]", "_", ...)` replaces unsafe characters.
- Duplicate underscores are collapsed.
- Names starting with digits get `COL_` added.

Teaching point: databases can be sensitive about column names, so cleaning identifiers prevents load failures.

### Lines 48-54: `clean_dataframe_columns`

This function cleans all DataFrame column names.

```python
cleaned_columns = [clean_identifier(str(column)) for column in dataframe.columns]
```

Loops over all original CSV columns and cleans them.

```python
if len(cleaned_columns) != len(set(cleaned_columns)):
```

Checks if two original columns became the same name after cleaning.

Example problem:

```text
Order Amount
Order-Amount
```

Both could become:

```text
ORDER_AMOUNT
```

The DAG stops instead of loading confusing data.

```python
dataframe.columns = cleaned_columns
```

Applies the cleaned names to the DataFrame.

### Lines 57-71: Extract Task Function

```python
def extract_from_s3(**context: Any) -> str:
```

Defines the function Airflow will run for extraction.

```python
try:
```

Starts exception handling.

```python
bucket_name = get_required_env("S3_BUCKET_NAME")
object_key = get_required_env("S3_OBJECT_KEY")
```

Reads the S3 bucket and object path from `.env`.

```python
aws_region = os.getenv("AWS_DEFAULT_REGION", "us-east-1")
```

Reads AWS region. If missing, defaults to `us-east-1`.

```python
PROJECT_TMP_DIR.mkdir(parents=True, exist_ok=True)
```

Creates the temporary folder if it does not exist.

```python
LOGGER.info(...)
```

Writes a useful log message before downloading.

```python
s3_client = boto3.client("s3", region_name=aws_region)
```

Creates an S3 client.

`boto3` automatically uses `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from the environment.

```python
s3_client.download_file(bucket_name, object_key, str(RAW_FILE_PATH))
```

Downloads the file from S3 into the Airflow container.

```python
return str(RAW_FILE_PATH)
```

Returns the file path. Airflow stores this return value in XCom.

```python
except Exception:
    LOGGER.exception(...)
    raise
```

Logs the full error and re-raises it so Airflow marks the task failed.

### Lines 74-91: Transform Task Function

```python
def transform_csv(**context: Any) -> str:
```

Defines the transformation task.

```python
task_instance = context["ti"]
```

Gets the Airflow task instance object.

```python
raw_file_path = task_instance.xcom_pull(task_ids="extract_from_s3")
```

Reads the file path returned by the extract task.

Teaching point: XCom is how small values move between Airflow tasks.

```python
if not raw_file_path:
```

Stops if the extract task did not provide a file path.

```python
dataframe = pd.read_csv(raw_file_path)
```

Reads the CSV into a Pandas DataFrame.

```python
LOGGER.info("Raw CSV contains %s rows and %s columns", ...)
```

Logs the shape of the source data.

```python
dataframe = clean_dataframe_columns(dataframe)
```

Cleans every column name.

```python
dataframe = dataframe.fillna(0)
```

Replaces null values with `0`.

```python
dataframe.to_csv(TRANSFORMED_FILE_PATH, index=False)
```

Writes the cleaned data to a new CSV file.

`index=False` prevents Pandas from adding an extra index column.

```python
return str(TRANSFORMED_FILE_PATH)
```

Returns the transformed file path for the load task.

### Lines 94-104: Snowflake Connection Function

```python
def get_snowflake_connection() -> snowflake.connector.SnowflakeConnection:
```

Defines a helper for creating a Snowflake connection.

```python
return snowflake.connector.connect(...)
```

Opens a connection using values from `.env`.

Important environment variables:

- `SNOWFLAKE_USER`
- `SNOWFLAKE_PASSWORD`
- `SNOWFLAKE_ACCOUNT`
- `SNOWFLAKE_WAREHOUSE`
- `SNOWFLAKE_DATABASE`
- `SNOWFLAKE_SCHEMA`
- `SNOWFLAKE_ROLE`

Database and schema are passed through `clean_identifier` so names are safe.

### Lines 107-112: Create Staging Table

```python
def create_stage_table(cursor, table_name, dataframe):
```

Defines a helper that creates the Snowflake staging table.

```python
column_definitions = ", ".join(f"{column} VARCHAR" for column in dataframe.columns)
```

Creates Snowflake column definitions from the DataFrame columns.

Example:

```text
CUSTOMER_ID VARCHAR, CUSTOMER_NAME VARCHAR, ORDER_AMOUNT VARCHAR
```

```python
create_sql = f"CREATE TABLE IF NOT EXISTS {table_name} ({column_definitions})"
```

Creates a SQL statement that only creates the table if it does not already exist.

```python
cursor.execute(create_sql)
```

Runs the SQL in Snowflake.

Teaching point: all columns are created as `VARCHAR` because this is a staging table. In production, a second modeled table can apply stricter data types.

### Lines 115-140: Load Task Function

```python
def load_to_snowflake(**context: Any) -> None:
```

Defines the Snowflake loading task.

```python
connection = None
```

Creates a variable for the connection so it can be closed later.

```python
task_instance = context["ti"]
```

Gets the current Airflow task instance.

```python
transformed_file_path = task_instance.xcom_pull(task_ids="transform_csv")
```

Gets the transformed CSV path returned by the transform task.

```python
table_name = clean_identifier(get_required_env("SNOWFLAKE_STAGE_TABLE"))
```

Reads and cleans the target Snowflake staging table name.

```python
dataframe = pd.read_csv(transformed_file_path).astype(str)
```

Reads the transformed CSV and converts values to strings.

Teaching point: staging tables often load raw cleaned data first, then apply types later in warehouse transformations.

```python
if dataframe.empty:
```

Checks for an empty file.

```python
connection = get_snowflake_connection()
```

Opens a Snowflake connection.

```python
cursor = connection.cursor()
```

Creates a cursor to run SQL.

```python
create_stage_table(cursor, table_name, dataframe)
```

Creates the Snowflake staging table if it does not exist.

```python
success, chunks, rows, output = write_pandas(...)
```

Loads the Pandas DataFrame into Snowflake.

```python
quote_identifiers=False
```

Tells Snowflake not to quote column names. This works because the code already cleaned names to uppercase identifiers.

```python
if not success:
```

Checks whether the load failed.

```python
LOGGER.info("Loaded %s rows into %s using %s chunks", ...)
```

Logs how many rows were loaded.

```python
finally:
    if connection is not None:
        connection.close()
```

Always closes the Snowflake connection.

Teaching point: closing database connections is important to avoid resource leaks.

### Lines 143-151: Airflow Default Arguments

```python
default_args = {
```

Defines shared task settings.

```python
"owner": "data-engineering-team"
```

Shows who owns the DAG.

```python
"depends_on_past": False
```

Allows each run to execute independently.

```python
"email": [os.getenv("ALERT_EMAIL", "your-email@example.com")]
```

Adds an email placeholder.

```python
"email_on_failure": False
"email_on_retry": False
```

Email is disabled until SMTP is configured.

```python
"retries": 3
```

Each task can retry three times.

```python
"retry_delay": timedelta(minutes=5)
```

Airflow waits five minutes between retries.

### Lines 154-163: DAG Definition

```python
with DAG(
```

Starts defining the DAG.

```python
dag_id="s3_to_snowflake_etl"
```

This is the DAG name visible in Airflow UI.

```python
description="Daily ETL pipeline that loads a cleaned S3 CSV into Snowflake"
```

Human-readable DAG description.

```python
default_args=default_args
```

Applies retry, owner, and email settings to tasks.

```python
start_date=datetime(2026, 1, 1)
```

Defines when the DAG becomes eligible to run.

```python
schedule="@daily"
```

Runs the DAG once per day.

```python
catchup=False
```

Prevents Airflow from automatically running all missed historical dates.

```python
max_active_runs=1
```

Only one run can be active at a time.

```python
tags=["s3", "snowflake", "pandas", "etl"]
```

Adds tags in the Airflow UI.

### Lines 164-179: Task Creation And Dependency Order

```python
extract_task = PythonOperator(...)
```

Creates the extract task.

```python
task_id="extract_from_s3"
```

Names the task.

```python
python_callable=extract_from_s3
```

Tells Airflow which Python function to run.

The same pattern is used for:

```python
transform_task = PythonOperator(...)
load_task = PythonOperator(...)
```

Final dependency:

```python
extract_task >> transform_task >> load_task
```

This tells Airflow:

```text
Run extract first.
Then run transform.
Then run load.
```

## 10. `docker-compose.yaml` Explanation

The Compose file defines the local Airflow platform.

Important sections:

### `x-airflow-common`

This is a reusable configuration block.

It avoids repeating the same Airflow setup in webserver, scheduler, and init services.

### `build`

```yaml
build:
  context: .
  dockerfile: Dockerfile
```

Builds the custom Airflow image from the local `Dockerfile`.

### `env_file`

```yaml
env_file:
  - path: .env
    required: false
```

Loads environment variables from `.env`.

`required: false` lets Docker Compose validate even before `.env` exists.

### Airflow Environment

```yaml
AIRFLOW__CORE__EXECUTOR: LocalExecutor
```

Uses LocalExecutor, which is good for local learning and can run tasks without Celery.

```yaml
AIRFLOW__DATABASE__SQL_ALCHEMY_CONN: postgresql+psycopg2://airflow:airflow@postgres/airflow
```

Tells Airflow to use the Postgres container as metadata database.

```yaml
AIRFLOW__CORE__LOAD_EXAMPLES: "false"
```

Stops Airflow from showing example DAGs.

### Volumes

```yaml
- ./dags:/opt/airflow/dags
```

Maps local DAG files into the container.

When students edit the DAG in VS Code, Airflow sees the change.

```yaml
- ./logs:/opt/airflow/logs
```

Saves Airflow logs on the local machine.

```yaml
- ./include:/opt/airflow/include
```

Makes SQL files available inside containers.

### `postgres`

Runs the metadata database for Airflow.

This database is for Airflow internals, not business data.

### `airflow-init`

Runs once to:

- migrate Airflow metadata tables.
- create an admin user.

### `airflow-webserver`

Runs the Airflow UI.

### `airflow-scheduler`

Reads DAGs and schedules task execution.

## 11. `Dockerfile` Explanation

```dockerfile
FROM apache/airflow:2.9.3-python3.11
```

Uses the official Airflow image.

```dockerfile
COPY requirements.txt /requirements.txt
```

Copies dependency list into the image.

```dockerfile
RUN pip install --no-cache-dir -r /requirements.txt
```

Installs Python libraries needed by the DAG.

## 12. `requirements.txt` Explanation

```text
boto3==1.34.131
```

AWS SDK used to download the CSV from S3.

```text
pandas==2.1.4
```

Used to read and clean CSV data.

```text
snowflake-connector-python[pandas]==3.11.0
```

Used to connect to Snowflake and load Pandas DataFrames.

## 13. `.env.example` Explanation

Airflow admin variables:

```text
AIRFLOW_ADMIN_USERNAME
AIRFLOW_ADMIN_PASSWORD
ALERT_EMAIL
```

AWS variables:

```text
AWS_ACCESS_KEY_ID
AWS_SECRET_ACCESS_KEY
AWS_DEFAULT_REGION
S3_BUCKET_NAME
S3_OBJECT_KEY
```

Snowflake variables:

```text
SNOWFLAKE_ACCOUNT
SNOWFLAKE_USER
SNOWFLAKE_PASSWORD
SNOWFLAKE_ROLE
SNOWFLAKE_WAREHOUSE
SNOWFLAKE_DATABASE
SNOWFLAKE_SCHEMA
SNOWFLAKE_STAGE_TABLE
```

Local task file variable:

```text
PROJECT_TMP_DIR
```

Teaching point: `.env.example` is documentation. `.env` is the real local secret file.

## 14. Snowflake SQL File Explanation

The SQL file contains:

```sql
CREATE DATABASE IF NOT EXISTS YOUR_DATABASE;
```

Creates a database if it does not exist.

```sql
CREATE SCHEMA IF NOT EXISTS YOUR_DATABASE.YOUR_SCHEMA;
```

Creates a schema inside the database.

```sql
USE DATABASE YOUR_DATABASE;
USE SCHEMA YOUR_SCHEMA;
```

Selects the active database and schema.

```sql
CREATE TABLE IF NOT EXISTS S3_CSV_STAGE (...)
```

Creates a sample staging table.

Important teaching point: this table script is an example. The DAG can create the staging table automatically based on the CSV columns.

## 15. What Happens When The DAG Runs

### Extract

Airflow runs `extract_from_s3`.

The task:

1. Reads S3 config from `.env`.
2. Creates an S3 client with boto3.
3. Downloads the CSV into `/opt/airflow/tmp/raw_s3_data.csv`.
4. Returns the file path through XCom.

### Transform

Airflow runs `transform_csv`.

The task:

1. Reads the raw file path from XCom.
2. Loads the CSV with Pandas.
3. Cleans column names.
4. Replaces nulls with `0`.
5. Saves a transformed CSV.
6. Returns the transformed path through XCom.

### Load

Airflow runs `load_to_snowflake`.

The task:

1. Reads the transformed file path from XCom.
2. Reads Snowflake config from `.env`.
3. Connects to Snowflake.
4. Creates the staging table if needed.
5. Loads the DataFrame using `write_pandas`.
6. Closes the Snowflake connection.

## 16. How To Read Airflow Logs

In the UI:

1. Open DAG `s3_to_snowflake_etl`.
2. Click a DAG run.
3. Click a task.
4. Click `Logs`.

Useful log messages:

```text
Starting S3 download
Downloaded S3 file
Raw CSV contains X rows and Y columns
Transformed CSV written
Ensuring Snowflake staging table exists
Loaded X rows into S3_CSV_STAGE
Marking task as SUCCESS
```

## 17. Common Problems And Fixes

### Problem: DAG does not appear

Run:

```bash
docker compose exec -T airflow-scheduler airflow dags list-import-errors
```

Fix Python syntax errors or missing libraries.

### Problem: S3 task fails with 403

Likely causes:

- Wrong AWS key.
- Wrong bucket name.
- Wrong object key.
- IAM user does not have `s3:GetObject`.

### Problem: Snowflake login fails

Likely causes:

- Wrong account identifier.
- Wrong username/password.
- Wrong role.
- Network or account access issue.

### Problem: Snowflake table error

Likely causes:

- Database does not exist.
- Schema does not exist.
- Role does not have permissions.
- Existing table has different columns from the CSV.

### Problem: Duplicate rows

This DAG appends data each time it runs.

If students run it three times, the same CSV rows will be loaded three times.

Teaching options:

- Keep append behavior for staging.
- Add `TRUNCATE TABLE` before loading for refresh behavior.
- Add a primary/business key and use merge logic for production.

## 18. Production Best Practices To Discuss

This project already includes:

- Environment variable configuration.
- Dockerized Airflow.
- Logging.
- Exception handling.
- Retries.
- Daily schedule.
- Separate extract, transform, and load tasks.
- Snowflake connector.
- S3 access with boto3.

For real production, discuss:

- Use Airflow Connections instead of raw `.env` secrets.
- Use AWS IAM roles instead of static access keys.
- Use Snowflake key-pair authentication.
- Add data quality checks.
- Add duplicate prevention or merge logic.
- Add alerting through SMTP, Slack, or Teams.
- Add tests for transformation logic.
- Add schema validation.
- Store raw and transformed files with run-specific names.
- Track load date and source file name in Snowflake.

## 19. Suggested Teaching Script

Use this classroom flow:

1. "We have a CSV in S3 and need it in Snowflake."
2. "This is an ETL problem: extract, transform, load."
3. "Airflow coordinates the three steps."
4. "Docker runs Airflow locally without manual installation."
5. "The DAG file is the brain of the pipeline."
6. "The `.env` file holds values that change by environment."
7. "The extract task downloads the CSV."
8. "The transform task cleans the data."
9. "The load task writes into Snowflake."
10. "The Airflow UI shows status and logs."
11. "Snowflake verifies the final result."

## 20. Final Student Exercise

Ask students to modify the pipeline:

1. Add a new column named `LOAD_DATE`.
2. Store the current date in that column.
3. Trigger the DAG.
4. Verify the new column in Snowflake.
5. Explain where in the code the change belongs.

Expected answer: the change belongs in the transform step before writing the transformed CSV.
