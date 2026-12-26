# Answer table

## Q1. Delivered orders after cleaning (16 weeks)

**316,981**

The base for every other metric.

```sql
SELECT COUNT(*) AS delivered_orders FROM orders;
```

## Q2. Net GMV by city since launch, ranked

**1. Bengaluru ₹32,123,772; 2. Mumbai ₹29,164,027; 3. Gurugram ₹17,017,373; 4. Hyderabad ₹16,815,853**

Bengaluru and Mumbai carry most of the business; compare with their night margins in Q7.

```sql
SELECT RANK() OVER (ORDER BY SUM(gmv - refund_amount) DESC) AS rank, city,
       ROUND(SUM(gmv - refund_amount), 2) AS net_gmv
FROM orders WHERE since_launch GROUP BY city ORDER BY rank;
```

## Q3. Night share of orders since launch (%)

**16.89**

Night is a sizeable minority of demand.

```sql
SELECT ROUND(100.0 * AVG(CAST(is_night AS INT)), 2) AS night_share_pct FROM orders WHERE since_launch;
```

## Q4. AOV: night vs day

**day: 575.30; night: 475.08**

Night baskets are smaller, so each order earns less gross margin.

```sql
SELECT period, ROUND(AVG(gmv), 2) AS aov FROM orders WHERE since_launch GROUP BY period ORDER BY period;
```

## Q5. On-time %: night vs day

**day: 66.58; night: 80.31**

Night promises 15 minutes and day promises 10, so the two percentages use different targets.

```sql
SELECT period, ROUND(100.0 * AVG(CAST(COALESCE(on_time, FALSE) AS INT)), 2) AS on_time_pct
FROM orders WHERE since_launch GROUP BY period ORDER BY period;
```

## Q6. Contribution margin per order: night vs day

**day: 97.17; night: -21.52**

Night covers its variable costs but not the store's fixed night cost.

```sql
-- Store cost comes from store_nights so that zero-order nights would still be charged.
WITH o AS (SELECT period, COUNT(*) AS orders, SUM(variable_margin) AS vm
           FROM orders WHERE since_launch GROUP BY period),
     s AS (SELECT SUM(night_store_cost) AS store_cost FROM store_nights)
SELECT period, ROUND((vm - CASE WHEN period = 'night' THEN store_cost ELSE 0 END) / orders, 2) AS cm_per_order
FROM o CROSS JOIN s ORDER BY period;
```

## Q7. City with most negative night CM per order

**Hyderabad (₹-52.14)**

Low-volume cities cannot spread the fixed store cost.

```sql
WITH o AS (SELECT city, COUNT(*) AS orders, SUM(variable_margin) AS vm
           FROM orders WHERE since_launch AND is_night GROUP BY city),
     s AS (SELECT city, SUM(night_store_cost) AS store_cost FROM store_nights GROUP BY city)
SELECT city, ROUND((vm - store_cost) / orders, 2) AS night_cm_per_order
FROM o JOIN s USING (city) ORDER BY night_cm_per_order;
```

## Q8. Night repeat rate (%)

**85.72% (7,687 of 8,968)**

Repeat use exists, but it is not proof that night delivery creates retention.

```sql
WITH c AS (SELECT customer_id, COUNT(*) AS n FROM orders WHERE since_launch AND is_night GROUP BY customer_id)
SELECT COUNT(*) AS night_customers, COUNT(*) FILTER (WHERE n >= 2) AS repeaters,
       ROUND(100.0 * COUNT(*) FILTER (WHERE n >= 2) / COUNT(*), 2) AS night_repeat_pct
FROM c;
```

## Q9. Refund rate (% of GMV): night vs day

**day: 1.81; night: 2.72**

Refunds are attributed to the original order's time.

```sql
-- refund_amount sits on the original order, so night/day follows the order, not the refund's timestamp.
SELECT period, ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 3) AS refund_rate_pct
FROM orders WHERE since_launch GROUP BY period ORDER BY period;
```

## Q10. Duplicate order rows removed

**3,702**

Exact copies and cross-system copies of the same order.

```sql
-- Extra copies of an order ID in the raw file (exact copies plus cross-system re-ingestion).
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed FROM raw_orders;
```

## Q11. Raw rows with UTC timestamps

**102,224**

All come from legacy_pos and were converted to IST.

```sql
SELECT COUNT(*) AS utc_rows FROM raw_orders WHERE created_at LIKE '%Z';
```

## Q12. Night orders per assigned user and % lift

**free 0.7467, control 0.6501, lift 14.85%**

Randomised estimate of the effect of waiving the fee.

```sql
WITH users AS (SELECT experiment_group, COUNT(*) AS assigned FROM experiment GROUP BY 1),
     n AS (SELECT experiment_group, COUNT(*) AS night_orders FROM orders
           WHERE since_launch AND is_night GROUP BY 1),
     r AS (SELECT experiment_group, assigned, night_orders, night_orders * 1.0 / assigned AS per_user
           FROM users JOIN n USING (experiment_group))
SELECT experiment_group, assigned, night_orders, ROUND(per_user, 4) AS night_orders_per_user,
       ROUND(100 * (per_user / MAX(per_user) FILTER (WHERE experiment_group = 'control') OVER () - 1), 2) AS lift_pct
FROM r ORDER BY experiment_group;
```
