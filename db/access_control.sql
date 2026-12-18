-- Run as the database owner after schema.sql; login users receive these NOLOGIN roles.
BEGIN;

-- Databases created before this script need the same column as a fresh Docker initialization.
ALTER TABLE commerce.member
    ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'commerce_logistics') THEN
        CREATE ROLE commerce_logistics NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'commerce_analytics') THEN
        CREATE ROLE commerce_analytics NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'commerce_sales') THEN
        CREATE ROLE commerce_sales NOLOGIN;
    END IF;
END;
$$;

GRANT USAGE ON SCHEMA commerce TO commerce_logistics, commerce_analytics, commerce_sales;

-- Keep order totals at one row per order so shipment weights cannot be double-counted.
CREATE OR REPLACE VIEW commerce.logistics_orders AS
SELECT
    t.order_id,
    t.member_id,
    a.membership_id,
    t.status,
    t.placed_at,
    t.completed_at,
    t.total_items_weight_kg
FROM commerce.order_totals AS t
JOIN commerce.member AS m ON m.member_id = t.member_id
JOIN commerce.membership_application AS a ON a.application_id = m.application_id;

CREATE OR REPLACE VIEW commerce.logistics_order_items AS
SELECT
    oi.order_id,
    oi.item_id,
    i.item_name,
    oi.quantity,
    oi.quantity * oi.unit_weight_kg AS line_weight_kg
FROM commerce.order_item AS oi
JOIN commerce.item AS i ON i.item_id = oi.item_id;

GRANT SELECT ON commerce.logistics_orders, commerce.logistics_order_items
    TO commerce_logistics;

-- Restrict order completion to one transition instead of granting table-wide UPDATE.
CREATE OR REPLACE FUNCTION commerce.complete_order(p_order_id BIGINT)
RETURNS BIGINT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    completed_order_id BIGINT;
BEGIN
    UPDATE commerce.sales_order
    SET status = 'completed', completed_at = CURRENT_TIMESTAMP
    WHERE order_id = p_order_id AND status = 'pending'
    RETURNING order_id INTO completed_order_id;

    IF completed_order_id IS NULL THEN
        RAISE EXCEPTION 'Order % does not exist or is not pending', p_order_id;
    END IF;
    RETURN completed_order_id;
END;
$$;

REVOKE ALL ON FUNCTION commerce.complete_order(BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION commerce.complete_order(BIGINT) TO commerce_logistics;

-- Analysts may read sales data and membership status, but not applicant contact fields.
GRANT SELECT ON commerce.sales_order, commerce.order_item, commerce.item,
    commerce.manufacturer, commerce.order_totals TO commerce_analytics;
GRANT SELECT (member_id, application_id, is_active, created_at)
    ON commerce.member TO commerce_analytics;
GRANT SELECT (application_id, membership_id)
    ON commerce.membership_application TO commerce_analytics;

-- Sales can add catalog records and deactivate old items; historical rows stay intact.
GRANT SELECT ON commerce.item, commerce.manufacturer TO commerce_sales;
GRANT INSERT (manufacturer_name) ON commerce.manufacturer TO commerce_sales;
GRANT INSERT (manufacturer_id, item_name, cost, weight_kg)
    ON commerce.item TO commerce_sales;
GRANT UPDATE (is_active) ON commerce.item TO commerce_sales;

COMMIT;
