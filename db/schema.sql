-- Successful applications are retained even when their generated membership IDs collide.
CREATE SCHEMA IF NOT EXISTS commerce;

CREATE TABLE commerce.membership_application (
    application_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_row INTEGER NOT NULL CHECK (source_row > 1),
    membership_id TEXT NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    email TEXT NOT NULL,
    date_of_birth DATE NOT NULL,
    mobile_no VARCHAR(8) NOT NULL CHECK (mobile_no ~ '^[0-9]{8}$'),
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT membership_application_source_unique UNIQUE (batch_id, source_file, source_row)
);

-- Internal member IDs distinguish applicants even when external membership IDs collide.
CREATE TABLE commerce.member (
    member_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id BIGINT NOT NULL UNIQUE
        REFERENCES commerce.membership_application (application_id) ON DELETE RESTRICT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE commerce.manufacturer (
    manufacturer_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manufacturer_name TEXT NOT NULL UNIQUE
);

CREATE TABLE commerce.item (
    item_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manufacturer_id BIGINT NOT NULL
        REFERENCES commerce.manufacturer (manufacturer_id) ON DELETE RESTRICT,
    item_name TEXT NOT NULL,
    cost NUMERIC(12, 2) NOT NULL CHECK (cost >= 0),
    weight_kg NUMERIC(12, 3) NOT NULL CHECK (weight_kg >= 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE commerce.sales_order (
    order_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    member_id BIGINT NOT NULL REFERENCES commerce.member (member_id) ON DELETE RESTRICT,
    placed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'completed', 'cancelled')),
    completed_at TIMESTAMPTZ,
    CONSTRAINT completed_order_timestamp_check CHECK (
        (status = 'completed' AND completed_at IS NOT NULL)
        OR (status <> 'completed' AND completed_at IS NULL)
    )
);

-- Snapshots preserve historical price and weight when the item catalog changes.
CREATE TABLE commerce.order_item (
    order_id BIGINT NOT NULL
        REFERENCES commerce.sales_order (order_id) ON DELETE RESTRICT,
    item_id BIGINT NOT NULL REFERENCES commerce.item (item_id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(12, 2) NOT NULL CHECK (unit_price >= 0),
    unit_weight_kg NUMERIC(12, 3) NOT NULL CHECK (unit_weight_kg >= 0),
    PRIMARY KEY (order_id, item_id)
);

-- Support collision checks, foreign-key maintenance, and common joins.
CREATE INDEX membership_application_membership_id_idx
    ON commerce.membership_application (membership_id);
CREATE INDEX sales_order_member_status_idx
    ON commerce.sales_order (member_id, status);
CREATE INDEX order_item_item_id_idx ON commerce.order_item (item_id);
CREATE INDEX item_manufacturer_id_idx ON commerce.item (manufacturer_id);

-- Transaction totals are derived from line-item snapshots, not duplicated in storage.
CREATE VIEW commerce.order_totals AS
SELECT
    o.order_id,
    o.member_id,
    o.placed_at,
    o.status,
    o.completed_at,
    COALESCE(SUM(oi.quantity * oi.unit_price), 0::NUMERIC) AS total_items_price,
    COALESCE(SUM(oi.quantity * oi.unit_weight_kg), 0::NUMERIC) AS total_items_weight_kg
FROM commerce.sales_order AS o
LEFT JOIN commerce.order_item AS oi ON oi.order_id = o.order_id
GROUP BY o.order_id;

-- A transaction lookup must never resolve a colliding external membership ID.
CREATE VIEW commerce.resolvable_member AS
SELECT m.member_id, a.membership_id
FROM commerce.member AS m
JOIN commerce.membership_application AS a ON a.application_id = m.application_id
WHERE NOT EXISTS (
    SELECT 1
    FROM commerce.membership_application AS other
    WHERE other.membership_id = a.membership_id
      AND other.application_id <> a.application_id
);
