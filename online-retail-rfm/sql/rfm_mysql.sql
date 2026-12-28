-- MySQL 8.0+ (CTE + window functions).
-- Preconditions: run schema.sql, create rfm_shop.orders_clean, and load the
-- cleaned CSV into that table. Adjust the database name if you changed it.
--
-- The default reference date matches src/rfm.py: the day after the last order.
-- Set @snapshot_date explicitly only when the business fixes another cut-off.
--
-- Important: NTILE divides customers into five equal-count buckets. src/rfm.py
-- uses qcut on rank(method="first"); raw R/F/M values should reconcile exactly,
-- but a few boundary customers may get a different score. The Python file is
-- the canonical source for scores and 8-class labels in the dashboard. Keep the
-- SQL version as a second implementation and disclose any tie-boundary drift.

USE rfm_shop;

SET @snapshot_date = (
  SELECT DATE_ADD(DATE(MAX(order_time)), INTERVAL 1 DAY)
  FROM orders_clean
);

-- Keep this equal to --high-threshold passed to src/rfm.py (default 4).
SET @high_threshold = 4;

-- To match a specific Python run, replace the expression above, for example:
-- SET @snapshot_date = DATE('2011-12-10');

WITH per_user AS (
  SELECT
    customer_id,
    MAX(order_time) AS last_order_time,
    COUNT(DISTINCT order_id) AS frequency,
    ROUND(SUM(amount), 2) AS monetary
  FROM orders_clean
  GROUP BY customer_id
),
base AS (
  SELECT
    customer_id,
    last_order_time,
    DATEDIFF(@snapshot_date, DATE(last_order_time)) AS recency,
    frequency,
    monetary
  FROM per_user
),
scored AS (
  SELECT
    customer_id,
    last_order_time,
    recency,
    frequency,
    monetary,
    6 - NTILE(5) OVER (
      ORDER BY recency ASC, customer_id ASC
    ) AS r_score,
    NTILE(5) OVER (
      ORDER BY frequency ASC, customer_id ASC
    ) AS f_score,
    NTILE(5) OVER (
      ORDER BY monetary ASC, customer_id ASC
    ) AS m_score
  FROM base
),
segmented AS (
  SELECT
    customer_id,
    last_order_time,
    recency,
    frequency,
    monetary,
    r_score,
    f_score,
    m_score,
    CASE
      WHEN r_score >= @high_threshold AND f_score >= @high_threshold AND m_score >= @high_threshold THEN '重要价值客户'
      WHEN r_score >= @high_threshold AND f_score < @high_threshold AND m_score >= @high_threshold THEN '重要发展客户'
      WHEN r_score < @high_threshold AND f_score >= @high_threshold AND m_score >= @high_threshold THEN '重要保持客户'
      WHEN r_score < @high_threshold AND f_score < @high_threshold AND m_score >= @high_threshold THEN '重要挽留客户'
      WHEN r_score >= @high_threshold AND f_score >= @high_threshold AND m_score < @high_threshold THEN '一般价值客户'
      WHEN r_score >= @high_threshold AND f_score < @high_threshold AND m_score < @high_threshold THEN '一般发展客户'
      WHEN r_score < @high_threshold AND f_score >= @high_threshold AND m_score < @high_threshold THEN '一般保持客户'
      ELSE '一般挽留客户'
    END AS segment
  FROM scored
)
SELECT
  customer_id,
  last_order_time,
  recency,
  frequency,
  monetary,
  r_score,
  f_score,
  m_score,
  segment
FROM segmented
ORDER BY monetary DESC, customer_id ASC;
