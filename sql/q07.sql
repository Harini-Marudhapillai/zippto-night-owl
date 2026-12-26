WITH o AS (SELECT city, COUNT(*) AS orders, SUM(variable_margin) AS vm
           FROM orders WHERE since_launch AND is_night GROUP BY city),
     s AS (SELECT city, SUM(night_store_cost) AS store_cost FROM store_nights GROUP BY city)
SELECT city, ROUND((vm - store_cost) / orders, 2) AS night_cm_per_order
FROM o JOIN s USING (city) ORDER BY night_cm_per_order;
