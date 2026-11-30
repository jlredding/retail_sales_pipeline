-- =====================================================================
-- Retail Sales Performance Pipeline: data checks
-- Part A runs BEFORE loading (profiles the file on the S3 stage).
-- Part B runs AFTER `python main.py`.
-- =====================================================================
USE ROLE SYSADMIN;
USE WAREHOUSE RETAIL_WH;

-- ---------------------------------------------------------------------
-- A1. Peek at the raw file without loading it
-- ---------------------------------------------------------------------
SELECT t.$1, t.$2, t.$3, t.$4, t.$5, t.$6
FROM @RETAIL_SALES.RAW.SALES_STAGE (FILE_FORMAT => 'RETAIL_SALES.RAW.CSV_FMT') t
LIMIT 10;

-- ---------------------------------------------------------------------
-- A2. Profile: read every field as text, then test conversions.
--     Expected: 100 rows, all "bad" counts 0, 2023-01-01 to 2023-04-10,
--     3 products, 4 regions.
-- ---------------------------------------------------------------------
WITH raw AS (
  SELECT t.$1::STRING AS date_txt,  t.$2::STRING AS product, t.$3::STRING AS region,
         t.$4::STRING AS units_txt, t.$5::STRING AS price_txt, t.$6::STRING AS sales_txt
  FROM @RETAIL_SALES.RAW.SALES_STAGE (FILE_FORMAT => 'RETAIL_SALES.RAW.CSV_FMT') t
),
typed AS (
  SELECT *,
         TRY_TO_DATE(date_txt)            AS d,
         TRY_TO_NUMBER(units_txt)         AS u,
         TRY_TO_DECIMAL(price_txt, 10, 2) AS p,
         TRY_TO_DECIMAL(sales_txt, 12, 2) AS s
  FROM raw
)
SELECT
  COUNT(*)                        AS total_rows,
  COUNT_IF(d IS NULL)             AS bad_or_null_dates,
  COUNT_IF(product IS NULL)       AS null_products,
  COUNT_IF(region IS NULL)        AS null_regions,
  COUNT_IF(u IS NULL)             AS bad_units,
  COUNT_IF(p IS NULL)             AS bad_prices,
  COUNT_IF(s IS NULL)             AS bad_sales,
  COUNT_IF(u <= 0)                AS nonpositive_units,
  COUNT_IF(ABS(u * p - s) > 0.01) AS sales_mismatches,
  MIN(d)                          AS first_date,
  MAX(d)                          AS last_date,
  COUNT(DISTINCT d)               AS distinct_dates,
  COUNT(DISTINCT product)         AS products,
  COUNT(DISTINCT region)          AS regions
FROM typed;

-- ---------------------------------------------------------------------
-- B1. Row counts through the layers (expect 100 / 0 / 100)
-- ---------------------------------------------------------------------
SELECT 'raw'      AS layer, COUNT(*) AS row_count FROM RETAIL_SALES.RAW.RAW_SALES
UNION ALL SELECT 'rejected', COUNT(*) FROM RETAIL_SALES.RAW.REJECTED_SALES
UNION ALL SELECT 'curated',  COUNT(*) FROM RETAIL_SALES.CURATED.CURATED_SALES;

-- ---------------------------------------------------------------------
-- B2. Partial-month flag (expect only 2023-04 = TRUE, 10 of 30 days)
-- ---------------------------------------------------------------------
SELECT YEAR_MONTH,
       COUNT(*)              AS rows_,
       MAX(DAYS_WITH_DATA)   AS days_with_data,
       MAX(DAYS_IN_MONTH)    AS days_in_month,
       MAX(IS_PARTIAL_MONTH) AS is_partial
FROM RETAIL_SALES.CURATED.CURATED_SALES
GROUP BY YEAR_MONTH
ORDER BY YEAR_MONTH;

-- ---------------------------------------------------------------------
-- B3. Reconciliation: every aggregate must add back to the same total
--     (expect 52,725.07 in every row)
-- ---------------------------------------------------------------------
SELECT 'curated'  AS source, SUM(TOTAL_SALES)   AS revenue FROM RETAIL_SALES.CURATED.CURATED_SALES
UNION ALL SELECT 'products', SUM(TOTAL_REVENUE) FROM RETAIL_SALES.ANALYTICS.PRODUCT_LEADERBOARD
UNION ALL SELECT 'regions',  SUM(TOTAL_REVENUE) FROM RETAIL_SALES.ANALYTICS.REGIONAL_SALES
UNION ALL SELECT 'months',   SUM(TOTAL_REVENUE) FROM RETAIL_SALES.ANALYTICS.MONTHLY_TREND
UNION ALL SELECT 'region x product', SUM(TOTAL_REVENUE) FROM RETAIL_SALES.ANALYTICS.REGION_PRODUCT_SALES;
