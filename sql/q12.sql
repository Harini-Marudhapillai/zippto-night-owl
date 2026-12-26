WITH users AS (SELECT experiment_group, COUNT(*) AS assigned FROM experiment GROUP BY 1),
     n AS (SELECT experiment_group, COUNT(*) AS night_orders FROM orders
           WHERE since_launch AND is_night GROUP BY 1),
     r AS (SELECT experiment_group, assigned, night_orders, night_orders * 1.0 / assigned AS per_user
           FROM users JOIN n USING (experiment_group))
SELECT experiment_group, assigned, night_orders, ROUND(per_user, 4) AS night_orders_per_user,
       ROUND(100 * (per_user / MAX(per_user) FILTER (WHERE experiment_group = 'control') OVER () - 1), 2) AS lift_pct
FROM r ORDER BY experiment_group;
