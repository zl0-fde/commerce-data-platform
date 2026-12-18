-- SYNTHETIC DEMO DATA. Creates a small catalog and randomized orders for already-loaded
-- members so the analytics queries return results. Not real business data.
-- Safe to re-run: the catalog is upserted and orders are generated only if none exist.
BEGIN;

SELECT setseed(0.42);

INSERT INTO commerce.manufacturer (manufacturer_name)
VALUES ('Northwind Goods'), ('Acme Home'), ('Bluepeak Outdoors'), ('Kitchenly')
ON CONFLICT (manufacturer_name) DO NOTHING;

INSERT INTO commerce.item (manufacturer_id, item_name, cost, weight_kg)
SELECT mf.manufacturer_id, v.item_name, v.cost, v.weight_kg
FROM (
    VALUES
        ('Northwind Goods', 'Ceramic Mug', 12.50, 0.350),
        ('Northwind Goods', 'Cotton Tote Bag', 8.90, 0.150),
        ('Acme Home', 'LED Desk Lamp', 39.00, 1.200),
        ('Acme Home', 'Memory Foam Pillow', 45.00, 0.900),
        ('Bluepeak Outdoors', 'Insulated Bottle', 24.00, 0.420),
        ('Bluepeak Outdoors', 'Trail Backpack', 89.00, 1.150),
        ('Kitchenly', 'Chef Knife', 59.00, 0.250),
        ('Kitchenly', 'Cast Iron Skillet', 49.00, 2.700)
) AS v (manufacturer_name, item_name, cost, weight_kg)
JOIN commerce.manufacturer AS mf ON mf.manufacturer_name = v.manufacturer_name
WHERE NOT EXISTS (SELECT 1 FROM commerce.item AS i WHERE i.item_name = v.item_name);

-- 1-3 orders per member; roughly 80% completed, 15% pending, 5% cancelled.
INSERT INTO commerce.sales_order (member_id, placed_at, status, completed_at)
SELECT
    s.member_id,
    s.placed_at,
    s.status,
    CASE WHEN s.status = 'completed' THEN s.placed_at + INTERVAL '2 days' END
FROM (
    SELECT
        m.member_id,
        TIMESTAMPTZ '2026-01-01 00:00:00+00' + r.placed_offset * INTERVAL '330 days' AS placed_at,
        CASE
            WHEN r.status_draw < 0.80 THEN 'completed'
            WHEN r.status_draw < 0.95 THEN 'pending'
            ELSE 'cancelled'
        END AS status
    FROM commerce.member AS m
    CROSS JOIN LATERAL generate_series(1, 1 + floor(random() * 3)::INT + 0 * m.member_id::INT) AS g (n)
    CROSS JOIN LATERAL (SELECT random() + 0 * g.n AS status_draw, random() AS placed_offset) AS r
    ORDER BY m.member_id, g.n
) AS s
WHERE NOT EXISTS (SELECT 1 FROM commerce.sales_order);

-- 1-3 distinct items per order, priced and weighed at purchase time.
INSERT INTO commerce.order_item (order_id, item_id, quantity, unit_price, unit_weight_kg)
SELECT o.order_id, pick.item_id, 1 + floor(random() * 3)::INT, pick.cost, pick.weight_kg
FROM commerce.sales_order AS o
CROSS JOIN LATERAL (
    SELECT i.item_id, i.cost, i.weight_kg
    FROM commerce.item AS i
    WHERE i.is_active
    ORDER BY random() + 0 * o.order_id
    LIMIT 1 + (o.order_id % 3)
) AS pick
WHERE NOT EXISTS (SELECT 1 FROM commerce.order_item AS x WHERE x.order_id = o.order_id);

COMMIT;

SELECT
    (SELECT COUNT(*) FROM commerce.item) AS items,
    (SELECT COUNT(*) FROM commerce.sales_order) AS orders,
    (SELECT COUNT(*) FROM commerce.order_item) AS order_lines;
