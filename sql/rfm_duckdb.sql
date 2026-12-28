-- Local DuckDB version of sql/rfm_mysql.sql.
-- It is here so the scoring logic can be executed and reconciled on a machine
-- without MySQL 8. The MySQL script remains the deliverable for a MySQL run.
-- Run after loading data/processed/orders_clean.csv.gz into a table named
-- orders_clean; src/verify_sql.py does that for you.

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
    DATE_DIFF('day', CAST(last_order_time AS DATE), DATE '2011-12-10') AS recency,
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
    6 - NTILE(5) OVER (ORDER BY recency ASC, customer_id ASC) AS r_score,
    NTILE(5) OVER (ORDER BY frequency ASC, customer_id ASC) AS f_score,
    NTILE(5) OVER (ORDER BY monetary ASC, customer_id ASC) AS m_score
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
      WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN '重要价值客户'
      WHEN r_score >= 4 AND f_score < 4 AND m_score >= 4 THEN '重要发展客户'
      WHEN r_score < 4 AND f_score >= 4 AND m_score >= 4 THEN '重要保持客户'
      WHEN r_score < 4 AND f_score < 4 AND m_score >= 4 THEN '重要挽留客户'
      WHEN r_score >= 4 AND f_score >= 4 AND m_score < 4 THEN '一般价值客户'
      WHEN r_score >= 4 AND f_score < 4 AND m_score < 4 THEN '一般发展客户'
      WHEN r_score < 4 AND f_score >= 4 AND m_score < 4 THEN '一般保持客户'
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
