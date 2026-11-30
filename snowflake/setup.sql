-- =====================================================================
-- Retail Sales Performance Pipeline: one-time Snowflake setup
-- Run top to bottom in a Snowsight worksheet (Run All).
-- Replace every <placeholder> first.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. Storage integration (ACCOUNTADMIN)
--    Snowflake assumes the IAM role in aws/; no AWS keys are stored.
--    The external ID is pinned so recreating the integration never
--    breaks the role's trust policy.
-- ---------------------------------------------------------------------
USE ROLE ACCOUNTADMIN;

CREATE STORAGE INTEGRATION IF NOT EXISTS RETAIL_S3_INT
  TYPE = EXTERNAL_STAGE
  STORAGE_PROVIDER = 'S3'
  ENABLED = TRUE
  STORAGE_AWS_ROLE_ARN = '<arn:aws:iam::<aws_account_id>:role/snowflake-retail-sales-role>'
  STORAGE_AWS_EXTERNAL_ID = 'retail_sales_ext_01'
  STORAGE_ALLOWED_LOCATIONS = ('s3://<your-bucket>/retail_sales/');

GRANT USAGE ON INTEGRATION RETAIL_S3_INT TO ROLE SYSADMIN;

-- Copy STORAGE_AWS_IAM_USER_ARN from this output into aws/trust_policy.json,
-- then paste that JSON into the IAM role's trust relationship.
DESC INTEGRATION RETAIL_S3_INT;

-- ---------------------------------------------------------------------
-- 2. Warehouse, database, schemas (SYSADMIN owns all project objects)
-- ---------------------------------------------------------------------
USE ROLE SYSADMIN;

CREATE WAREHOUSE IF NOT EXISTS RETAIL_WH
  WAREHOUSE_SIZE = XSMALL
  AUTO_SUSPEND = 60
  AUTO_RESUME = TRUE;

CREATE DATABASE IF NOT EXISTS RETAIL_SALES;
CREATE SCHEMA IF NOT EXISTS RETAIL_SALES.RAW;        -- as-is copy + rejects
CREATE SCHEMA IF NOT EXISTS RETAIL_SALES.CURATED;    -- typed, enriched
CREATE SCHEMA IF NOT EXISTS RETAIL_SALES.ANALYTICS;  -- metric tables for the dashboard
CREATE SCHEMA IF NOT EXISTS RETAIL_SALES.APPS;       -- Streamlit app

USE WAREHOUSE RETAIL_WH;

-- ---------------------------------------------------------------------
-- 3. File format and external stage
-- ---------------------------------------------------------------------
CREATE OR REPLACE FILE FORMAT RETAIL_SALES.RAW.CSV_FMT
  TYPE = CSV
  SKIP_HEADER = 1
  FIELD_OPTIONALLY_ENCLOSED_BY = '"'
  NULL_IF = ('', 'NULL')
  TRIM_SPACE = TRUE;

CREATE OR REPLACE STAGE RETAIL_SALES.RAW.SALES_STAGE
  STORAGE_INTEGRATION = RETAIL_S3_INT
  URL = 's3://<your-bucket>/retail_sales/raw/'
  FILE_FORMAT = RETAIL_SALES.RAW.CSV_FMT;

-- ---------------------------------------------------------------------
-- 4. Verify (after the IAM trust policy is updated)
-- ---------------------------------------------------------------------
USE ROLE ACCOUNTADMIN;
SELECT SYSTEM$VALIDATE_STORAGE_INTEGRATION(
  'RETAIL_S3_INT', 's3://<your-bucket>/retail_sales/raw/', 'sales.csv', 'read');

USE ROLE SYSADMIN;
LIST @RETAIL_SALES.RAW.SALES_STAGE;   -- expect one row: sales.csv

-- ---------------------------------------------------------------------
-- 5. Key-pair login for the local Snowpark pipeline (ACCOUNTADMIN)
--    Paste the public key as ONE line, without the BEGIN/END lines.
-- ---------------------------------------------------------------------
-- USE ROLE ACCOUNTADMIN;
-- ALTER USER <your_user> SET RSA_PUBLIC_KEY='<public key>';
-- DESC USER <your_user>;   -- RSA_PUBLIC_KEY_FP should match your local fingerprint
