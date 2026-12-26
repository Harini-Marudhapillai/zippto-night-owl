SELECT RANK() OVER (ORDER BY SUM(gmv - refund_amount) DESC) AS rank, city,
       ROUND(SUM(gmv - refund_amount), 2) AS net_gmv
FROM orders WHERE since_launch GROUP BY city ORDER BY rank;
