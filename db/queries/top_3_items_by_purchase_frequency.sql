-- "Frequently bought" means units sold in completed orders, not order count.
SELECT
    i.item_id,
    i.item_name,
    SUM(oi.quantity) AS units_sold,
    COUNT(DISTINCT oi.order_id) AS order_count
FROM commerce.item AS i
JOIN commerce.order_item AS oi ON oi.item_id = i.item_id
JOIN commerce.sales_order AS o ON o.order_id = oi.order_id
WHERE o.status = 'completed'
GROUP BY i.item_id, i.item_name
ORDER BY units_sold DESC, order_count DESC, i.item_id
LIMIT 3;
