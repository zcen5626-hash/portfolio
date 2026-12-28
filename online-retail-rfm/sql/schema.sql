-- MySQL 8.0+ schema for the cleaned order-line table.
-- The repository uses the database name rfm_shop; change it consistently in
-- schema.sql and rfm_mysql.sql if you use another name.

CREATE DATABASE IF NOT EXISTS rfm_shop
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE rfm_shop;

CREATE TABLE IF NOT EXISTS orders_clean (
  order_id    VARCHAR(64)  NOT NULL,
  customer_id VARCHAR(64)  NOT NULL,
  order_time  DATETIME     NOT NULL,
  quantity    DECIMAL(18, 4) NULL,
  unit_price  DECIMAL(18, 4) NULL,
  amount      DECIMAL(18, 4) NOT NULL,
  stock_code  VARCHAR(64)  NULL,
  description VARCHAR(255) NULL,
  country     VARCHAR(100) NULL,
  KEY idx_orders_customer (customer_id),
  KEY idx_orders_time (order_time),
  KEY idx_orders_order (order_id)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci;
