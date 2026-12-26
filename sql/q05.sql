SELECT period, ROUND(100.0 * AVG(CAST(COALESCE(on_time, FALSE) AS INT)), 2) AS on_time_pct
FROM orders WHERE since_launch GROUP BY period ORDER BY period;
