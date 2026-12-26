SELECT ROUND(100.0 * AVG(CAST(is_night AS INT)), 2) AS night_share_pct FROM orders WHERE since_launch;
