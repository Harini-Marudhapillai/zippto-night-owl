-- Extra copies of an order ID in the raw file (exact copies plus cross-system re-ingestion).
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed FROM raw_orders;
