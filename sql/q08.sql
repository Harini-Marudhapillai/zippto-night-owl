WITH c AS (SELECT customer_id, COUNT(*) AS n FROM orders WHERE since_launch AND is_night GROUP BY customer_id)
SELECT COUNT(*) AS night_customers, COUNT(*) FILTER (WHERE n >= 2) AS repeaters,
       ROUND(100.0 * COUNT(*) FILTER (WHERE n >= 2) / COUNT(*), 2) AS night_repeat_pct
FROM c;
