-- Spending is the sum of completed-order line-item prices, including quantity.
SELECT
    m.member_id,
    a.membership_id,
    SUM(t.total_items_price) AS total_spent
FROM commerce.member AS m
JOIN commerce.membership_application AS a ON a.application_id = m.application_id
JOIN commerce.order_totals AS t ON t.member_id = m.member_id
WHERE t.status = 'completed'
GROUP BY m.member_id, a.membership_id
ORDER BY total_spent DESC, m.member_id
LIMIT 10;
