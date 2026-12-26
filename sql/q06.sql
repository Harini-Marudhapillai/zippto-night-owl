-- Store cost comes from store_nights so that zero-order nights would still be charged.
WITH o AS (SELECT period, COUNT(*) AS orders, SUM(variable_margin) AS vm
           FROM orders WHERE since_launch GROUP BY period),
     s AS (SELECT SUM(night_store_cost) AS store_cost FROM store_nights)
SELECT period, ROUND((vm - CASE WHEN period = 'night' THEN store_cost ELSE 0 END) / orders, 2) AS cm_per_order
FROM o CROSS JOIN s ORDER BY period;
