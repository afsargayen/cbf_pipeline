-- =========================================================
-- COMPLETE SNOWFLAKE SETUP SCRIPT
-- Amazon S3 -> Airflow -> Snowflake Staging Layer
-- =========================================================

-- =========================================================
-- USE ADMIN ROLE
-- =========================================================

USE ROLE ACCOUNTADMIN;

-- =========================================================
-- CREATE OR REPLACE WAREHOUSE
-- =========================================================

CREATE OR REPLACE WAREHOUSE COMPUTE_WH
WITH
    WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE;

-- =========================================================
-- USE WAREHOUSE
-- =========================================================

USE WAREHOUSE COMPUTE_WH;

-- =========================================================
-- CREATE OR REPLACE DATABASE
-- =========================================================

CREATE OR REPLACE DATABASE RETAIL_DB;

-- =========================================================
-- USE DATABASE
-- =========================================================

USE DATABASE RETAIL_DB;

-- =========================================================
-- CREATE OR REPLACE SCHEMA
-- =========================================================

CREATE OR REPLACE SCHEMA STAGING;

-- =========================================================
-- USE SCHEMA
-- =========================================================

USE SCHEMA STAGING;

-- =========================================================
-- CREATE OR REPLACE STAGING TABLE
-- =========================================================

CREATE OR REPLACE TABLE S3_CSV_STAGE (

    ITEM_FAT_CONTENT STRING,
    ITEM_IDENTIFIER STRING,
    ITEM_TYPE STRING,

    OUTLET_ESTABLISHMENT_YEAR INTEGER,
    OUTLET_IDENTIFIER STRING,
    OUTLET_LOCATION_TYPE STRING,
    OUTLET_SIZE STRING,
    OUTLET_TYPE STRING,

    ITEM_VISIBILITY FLOAT,
    ITEM_WEIGHT FLOAT,

    SALES FLOAT,
    RATING FLOAT

);

-- =========================================================
-- VERIFY OBJECTS
-- =========================================================

SHOW WAREHOUSES;

SHOW DATABASES;

SHOW SCHEMAS;

SHOW TABLES;

-- =========================================================
-- CHECK TABLE STRUCTURE
-- =========================================================

DESC TABLE S3_CSV_STAGE;

-- =========================================================
-- TEST INSERT
-- =========================================================

INSERT INTO S3_CSV_STAGE
VALUES (
    'Low Fat',
    'FDX32',
    'Snack Foods',
    2015,
    'OUT049',
    'Tier 1',
    'Medium',
    'Supermarket Type1',
    0.045,
    12.5,
    2500.75,
    4.5
);

-- =========================================================
-- VERIFY DATA
-- =========================================================

SELECT * FROM S3_CSV_STAGE;

-- =========================================================
-- SUCCESS MESSAGE
-- =========================================================

SELECT 'SNOWFLAKE SETUP COMPLETED SUCCESSFULLY' AS STATUS;
