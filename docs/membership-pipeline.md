# Membership ingestion pipeline

The pipeline turns raw membership-application CSV drops into two curated, consolidated datasets: **successful** applications (with a generated `membership_id`) for downstream systems, and **unsuccessful** applications with machine-readable failure reasons for review.

```mermaid
flowchart LR
    A[data/input/&lt;batch&gt;/*.csv] --> B[ingestion<br/>discover + schema contract]
    B --> C[normalization<br/>names, dates]
    C --> D[validation<br/>eligibility rules + membership ID]
    D --> E[output<br/>atomic CSV write]
    E --> F[data/output/successful/&lt;batch&gt;.csv]
    E --> G[data/output/unsuccessful/&lt;batch&gt;.csv]
    F --> H[member_store<br/>idempotent load to PostgreSQL]
```

| Stage | Module | Responsibility |
| --- | --- | --- |
| Ingestion | [`ingestion.py`](../src/membership_pipeline/ingestion.py) | Discover every CSV in the batch folder in a deterministic order; fail fast on missing or duplicate columns; keep `source_file` / `source_row` lineage for every record. |
| Normalization | [`normalization.py`](../src/membership_pipeline/normalization.py) | Collapse whitespace, strip honorifics (`Mr`, `Dr`, …) and suffixes (`Jr`, `PhD`, …), split `first_name` / `last_name`; parse four birth-date formats to `YYYYMMDD`. Unparseable values become issues, not crashes. |
| Validation | [`validation.py`](../src/membership_pipeline/validation.py) | Apply eligibility rules, compute `above_18`, collect **all** failure reasons per row, and generate the membership ID for eligible applicants. |
| Output | [`output.py`](../src/membership_pipeline/output.py) | Stage both files as temp files in the target folder, then `os.replace` them, so readers never see a half-written batch and reruns overwrite cleanly. Reports membership-ID collisions. |
| Scheduling | [`hourly.py`](../src/membership_pipeline/hourly.py) | Resolve the previous completed hour and run that batch; `--batch-id` allows backfills and reruns. |
| Load | [`member_store.py`](../src/membership_pipeline/member_store.py) | Validate the successful-output contract and load it into PostgreSQL in one transaction (see [data-model.md](data-model.md)). |

## Input contract

Each CSV must have a header containing `name`, `email`, `date_of_birth`, and `mobile_no`; extra columns are ignored. Supported birth-date formats: `YYYY-MM-DD`, `YYYY/MM/DD`, `MM/DD/YYYY`, `DD-MM-YYYY`.

## Business rules

An application is successful only when all of the following hold:

| Rule | Failure reason |
| --- | --- |
| Name is present after cleaning | `missing_name` |
| Mobile number is exactly 8 digits | `invalid_mobile_no` |
| Email is well-formed and its domain ends in `.com` or `.net` | `invalid_email` |
| Birth date is present and parseable | `missing_date_of_birth` / `invalid_date_of_birth` |
| Applicant is strictly over 18 on the reference date 2022-01-01 | `not_over_18` |

Successful rows get `membership_id = <last_name>_<first 5 hex chars of SHA256(YYYYMMDD)>`. Multiple reasons are joined with `|` in `failure_reasons`, so one review pass sees every problem with a row.

## Batch layout

Files that arrive during one hour form one batch folder named after the hour, e.g. `data/input/20260923T0900/`. At five past the next hour the scheduler processes that completed batch and writes:

```text
data/output/successful/20260923T0900.csv
data/output/unsuccessful/20260923T0900.csv
```

The batch ID is part of the output path, so each run is **idempotent**: rerunning a batch replaces exactly that batch's files and nothing else.

## Run it

```sh
python -m pip install -e ".[dev]"

# Process the bundled sample batch
python -m membership_pipeline --input-dir data/input/sample --output-dir data/output --batch-id sample

# Process the previous hour (what the scheduler runs), or backfill a given hour
python -m membership_pipeline.hourly
python -m membership_pipeline.hourly --batch-id 20260923T0900
```

Each run prints a JSON run summary (file count, row counts, normalization issues, output paths, duplicate IDs) that can be shipped to a log aggregator.

### Sample results

The sample batch (2 files, 4,999 rows) produces **526 successful** and **4,473 unsuccessful** applications. The ID formula yields one collision, `Williamson_2b72a`; both eligible applicants are kept and the collision is reported rather than silently dropped. The database model handles it with an internal surrogate key.

## Scheduling with cron

On Linux / WSL:

```sh
python3 -m venv .venv-linux
.venv-linux/bin/python -m pip install -e .
crontab -e   # paste scripts/membership-hourly.cron, with REPO set to the absolute repo path
```

```cron
REPO=/absolute/path/to/commerce-data-platform
5 * * * * cd "$REPO" && "$REPO/.venv-linux/bin/python" -m membership_pipeline.hourly >> "$REPO/data/cron.log" 2>&1
```

Check the schedule with `crontab -l` and recent runs with `tail -n 20 data/cron.log`. The job is a plain CLI call, so moving to Airflow, Dagster, or a cloud scheduler only replaces this wrapper.
