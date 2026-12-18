# Commerce Data Platform

An end-to-end data engineering project for an e-commerce business: an **hourly batch pipeline** that cleans and validates membership applications, a **PostgreSQL data model** for members and sales, **role-based access control** for the teams that use it, and a **cloud reference architecture** for a companion image-processing workload.

```mermaid
flowchart LR
    subgraph Ingest["Hourly ingestion (Python)"]
        IN[/"data/input/&lt;hour&gt;/*.csv<br/>varying file count"/] --> ING[Ingest + schema contract]
        ING --> NORM[Normalize<br/>names, dates]
        NORM --> VAL[Validate<br/>rules + membership ID]
        VAL --> OUT[Atomic batch write]
    end
    OUT --> OK[/"successful/&lt;hour&gt;.csv"/]
    OUT --> BAD[/"unsuccessful/&lt;hour&gt;.csv<br/>+ failure_reasons"/]
    OK --> LOAD[Idempotent loader]
    subgraph PG["PostgreSQL · commerce schema"]
        LOAD --> MEM[(applications · members)]
        MEM --- SALES[(orders · items · manufacturers)]
        SALES --> VIEWS[order_totals · team views]
    end
    VIEWS --> LOG[Logistics]
    VIEWS --> ANA[Analytics · read-only]
    VIEWS --> SAL[Sales · catalog]
    CRON([cron · :05 every hour]) -.triggers.-> ING
```

## Highlights

- **Data contracts at both ends.** Input files are checked for required / duplicate columns before any processing; the loader re-validates the successful-output contract before writing to the database.
- **Row-level lineage.** Every output and database row carries `source_file` and `source_row`, so any record can be traced back to the exact line it came from.
- **Explainable rejections.** Unsuccessful rows list *all* failure reasons (`invalid_email|not_over_18`), not just the first.
- **Idempotent, rerunnable batches.** Outputs are keyed by batch ID and written atomically (temp file + `os.replace`); the loader uses a natural key with `ON CONFLICT` and detects source rows that changed after import.
- **Honest handling of ID collisions.** The business membership-ID formula can collide; collisions are reported, both applicants are kept, and the database keys on an internal surrogate ID.
- **Least-privilege access.** Team roles get purpose-built views and column grants; order completion is a guarded `SECURITY DEFINER` function instead of table-wide `UPDATE`.
- **CI with a real database.** GitHub Actions runs lint, unit tests, a reproducibility check on the sample batch, and a PostgreSQL job that applies the DDL, loads members twice, seeds demo sales, and runs the analytics queries under the analytics role.

## Tech stack

Python 3.11 (standard library pipeline, `psycopg` 3 loader) · PostgreSQL 15 · Docker Compose · cron · pytest · ruff · GitHub Actions · AWS (design only)

## Quick start

```sh
python -m pip install -e ".[dev,db]"
python -m pytest -q

# 1. Run the pipeline on the bundled sample batch (2 files, 4,999 rows)
python -m membership_pipeline --input-dir data/input/sample --output-dir data/output --batch-id sample
#    -> 526 successful, 4,473 unsuccessful, 1 reported ID collision

# 2. Start PostgreSQL (schema and roles are applied on first start)
cp .env.example .env          # set POSTGRES_PASSWORD
docker compose up -d --build --wait

# 3. Load members, seed synthetic demo sales, run the analytics queries
python -m membership_pipeline.member_store --input data/output/successful/sample.csv
docker compose exec -T postgres psql -U postgres -d commerce -f - < db/seed/demo_sales.sql
docker compose exec -T postgres psql -U postgres -d commerce -f - < db/queries/top_10_members_by_spending.sql
```

A `Makefile` wraps the same steps (`make run-sample`, `make db-up`, `make load-members`, `make seed-demo`, `make queries`).

## Repository layout

```text
src/membership_pipeline/   ingestion → normalization → validation → output; hourly runner; DB loader
tests/                     unit tests for every stage
data/input/sample/         sample raw application files
data/output/               processed sample outputs (successful / unsuccessful)
db/                        Dockerfile, schema.sql, access_control.sql, analytics queries, demo seed
scripts/                   cron schedule
docs/                      pipeline, data model, access control, AWS design note, diagrams
```

## Documentation

| Topic | Document |
| --- | --- |
| Pipeline stages, business rules, batch layout, scheduling | [docs/membership-pipeline.md](docs/membership-pipeline.md) |
| ER diagrams, loader semantics, analytics queries, indexes | [docs/data-model.md](docs/data-model.md) |
| Team roles and privilege design | [docs/access-control.md](docs/access-control.md) |
| AWS image-processing pipeline with 7-day retention (design note) | [docs/design/aws-image-pipeline.md](docs/design/aws-image-pipeline.md) |

## Design decisions and trade-offs

| Decision | Why | Trade-off |
| --- | --- | --- |
| Pure-Python stages over pandas/Spark | Hourly batches are small; plain dataclasses keep each rule unit-testable and dependency-free | Would need a columnar engine (DuckDB, Spark) at much larger volumes |
| Folder-per-hour batches, processed at :05 | A 5-minute grace period for files still landing; the batch ID doubles as an idempotency key | Files that land after :05 for the previous hour need a rerun (`--batch-id`) |
| Keep colliding membership IDs | Dropping a valid applicant is worse than a non-unique business ID | Consumers must look members up by `member_id` or via `resolvable_member` |
| Derive order totals in a view | One source of truth for price and weight | Aggregation at read time; materialize if order volume grows |
| Soft-delete catalog items | Preserves order history and FK integrity | Catalog queries must filter `is_active` |

## Roadmap

- Move scheduling from cron to Airflow (one task per stage) with run-summary metrics and alerting.
- Land outputs as Parquet in object storage and register them in a catalog.
- Add data-quality checks (row-count drift, rejection-rate thresholds) that fail the run.
- Add a dbt layer for sales marts on top of the `commerce` schema.
