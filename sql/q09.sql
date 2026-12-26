-- refund_amount sits on the original order, so night/day follows the order, not the refund's timestamp.
SELECT period, ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 3) AS refund_rate_pct
FROM orders WHERE since_launch GROUP BY period ORDER BY period;
