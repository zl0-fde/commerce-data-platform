# Commerce data model (PostgreSQL)

The `commerce` schema stores members (sourced from the ingestion pipeline), the item catalog, and sales transactions. Full DDL: [schema.sql](../db/schema.sql). The diagrams show key fields only; `PK` = primary key, `FK` = foreign key, `UK` = unique key, and connector labels give cardinality (`0..N` = zero or many).

## Applications and members

![Application-to-member relationship](assets/membership-er.svg)

- `membership_application` keeps every successful application with its lineage (`batch_id`, `source_file`, `source_row`). That triple is unique, which makes loads idempotent.
- `member.application_id` is `FK + UK`: one application yields at most one member, and every member comes from exactly one application.
- Orders reference the internal surrogate `member_id`, not the generated `membership_id`. The business ID formula can collide (the sample has two applicants with `Williamson_2b72a`), so it is stored but never used as a key. The `commerce.resolvable_member` view returns only unambiguous `membership_id → member_id` matches for systems that must look a member up by business ID.

## Sales

![Sales entity-relationship diagram](assets/sales-er.svg)

- `member` 1 → N `sales_order`; `sales_order` 1 → N `order_item`; `item` 1 → N `order_item`; `manufacturer` 1 → N `item`.
- `order_item` snapshots `unit_price` and `unit_weight_kg` at purchase time, so catalog price changes never rewrite history.
- Order totals (price and weight) are **derived** in the `commerce.order_totals` view instead of being stored twice.
- `sales_order.status` is constrained to `pending | completed | cancelled`, and a check constraint ties `completed_at` to the `completed` status.
- Items with sales history are retired with `is_active = false` rather than deleted; foreign keys use `ON DELETE RESTRICT`.

## Loading members

`member_store` validates the whole successful CSV before touching the database, then loads it in one transaction:

1. Take a transaction-level advisory lock so concurrent loaders serialize.
2. `INSERT … ON CONFLICT (batch_id, source_file, source_row) DO NOTHING`. If a row already exists, compare it with the incoming row and fail loudly if the source changed after import.
3. Create a `member` for every application that does not have one yet.
4. Report inserted / existing / new-member counts and the number of ambiguous membership IDs.

Reloading the same batch is a no-op; the sample creates 526 applications and 526 members on the first run and none on later runs.

## Run locally

```sh
cp .env.example .env            # then set POSTGRES_PASSWORD; .env is git-ignored
docker compose up -d --build    # PostgreSQL 15 on 127.0.0.1:5433, schema + roles applied on first init
python -m pip install -e ".[db]"
python -m membership_pipeline.member_store --input data/output/successful/sample.csv
```

The loader reads `PGPASSWORD` from the environment or prompts for it.

### Demo sales data

The ingestion feed contains members only. To exercise the analytics queries, [demo_sales.sql](../db/seed/demo_sales.sql) inserts a small **synthetic** catalog and randomized orders for the loaded members (fixed random seed, runs once):

```sh
docker compose exec -T postgres psql -U postgres -d commerce -v ON_ERROR_STOP=1 -f - < db/seed/demo_sales.sql
```

## Analytics queries

| Question | Query | Definition |
| --- | --- | --- |
| Top 10 members by spending | [top_10_members_by_spending.sql](../db/queries/top_10_members_by_spending.sql) | Sum of `quantity × unit_price` over **completed** orders |
| Top 3 most frequently bought items | [top_3_items_by_purchase_frequency.sql](../db/queries/top_3_items_by_purchase_frequency.sql) | Units sold in completed orders; distinct order count breaks ties |

```sh
docker compose exec -T postgres psql -U postgres -d commerce -f - < db/queries/top_10_members_by_spending.sql
```

Both queries run under the read-only `commerce_analytics` role without touching applicant contact fields (see [access-control.md](access-control.md)).

## Indexes

| Index | Supports |
| --- | --- |
| `membership_application (membership_id)` | collision checks and business-ID lookups |
| `sales_order (member_id, status)` | per-member spend over completed orders |
| `order_item (item_id)` | item popularity, FK checks on item retirement |
| `item (manufacturer_id)` | manufacturer joins, FK checks |
