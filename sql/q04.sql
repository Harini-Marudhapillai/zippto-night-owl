SELECT period, ROUND(AVG(gmv), 2) AS aov FROM orders WHERE since_launch GROUP BY period ORDER BY period;
