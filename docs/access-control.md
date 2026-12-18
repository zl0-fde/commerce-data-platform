# Database access control

Grants live in [access_control.sql](../db/access_control.sql). A fresh database container runs it right after the schema; for an existing database, run it as the owner:

```sh
docker compose exec -T postgres psql -U postgres -d commerce -v ON_ERROR_STOP=1 -f - < db/access_control.sql
```

The script is re-runnable (roles are created only if missing, views use `CREATE OR REPLACE`).

## Team roles

| Role | Can read | Can change |
| --- | --- | --- |
| `commerce_logistics` | `logistics_orders` (one row per order, incl. total weight) and `logistics_order_items` (one row per line); no contact or price fields | Only `complete_order(order_id)`: moves a `pending` order to `completed` |
| `commerce_analytics` | Sales tables and `order_totals`; member ID, generated `membership_id`, and `is_active`; **no** email, mobile number, or birth date | Nothing (read-only) |
| `commerce_sales` | Item and manufacturer catalog | Add manufacturers and items; retire an item via `item.is_active = false` |

## Design choices

- **Least privilege through views and column grants.** Teams get purpose-built views or column-level `SELECT`, never whole tables containing PII.
- **State transitions through a function, not `UPDATE`.** `complete_order` is `SECURITY DEFINER` with a pinned `search_path`; it updates exactly one pending order and raises otherwise. Logistics has no direct `UPDATE` on `sales_order`.
- **Soft delete for catalog items.** `DELETE` is not granted because historical orders reference items; retiring an item is a column update.
- **Membership status** (`member.is_active`) belongs to the membership service, not to any of these team roles.
- **Group roles, not shared logins.** The three roles are `NOLOGIN`. A DBA creates individual login users (or maps SSO identities) and grants them a team role, so access is auditable per person. No credentials are stored in this repository.
