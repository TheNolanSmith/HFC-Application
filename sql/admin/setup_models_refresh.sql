-- =============================================================================
-- HFC-Application · model-refresh login (L3 / L2 / The Meg)
--
--   user       SVC_MODELS_REFRESH        key-pair only, TYPE = SERVICE
--   role       SVC_MODELS_REFRESH_ROLE   SELECT on HFC_DATA.MARTS, nothing else,
--                                       except INSERT + SELECT on its own run log
--   warehouse  HFC_WH_MODELS_REFRESH     X-Small, 60 s auto-suspend, own monitor
--
-- The role cannot create, change or drop anything. The marts stay owned by
-- SVC_DBT_ROLE; this role only reads them.
--
-- DO NOT RUN THIS TEMPLATE DIRECTLY. Run:
--     .venv\Scripts\python scripts\service_login.py create all
-- (or create SVC_MODELS_REFRESH). It makes the key, fills in the public key,
-- appends sql\admin\setup_checks.sql and copies the result to the clipboard.
-- Paste into a Snowsight worksheet, Run All as ACCOUNTADMIN, download the last
-- result as CSV to data\setup_check.csv.
--
-- Safe to re-run: every statement is IF NOT EXISTS / idempotent.
-- =============================================================================

-- ---- 1. warehouse ------------------------------------------------------------
USE ROLE SYSADMIN;
CREATE WAREHOUSE IF NOT EXISTS HFC_WH_MODELS_REFRESH
    WAREHOUSE_SIZE = XSMALL
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE
    STATEMENT_TIMEOUT_IN_SECONDS = 1800
    COMMENT = 'HFC-Application model refresh (L3/L2/Meg) - read-only exports from MARTS';

-- Guard against a runaway loop. Refresh reads are tiny (all of HFC_WH_DBT,
-- dbt included, used 1.85 credits in the last 30 days).
USE ROLE ACCOUNTADMIN;
CREATE RESOURCE MONITOR IF NOT EXISTS RM_HFC_WH_MODELS_REFRESH
    WITH CREDIT_QUOTA = 5
         FREQUENCY = MONTHLY
         START_TIMESTAMP = IMMEDIATELY
    TRIGGERS ON 80 PERCENT DO NOTIFY
             ON 100 PERCENT DO NOTIFY
             ON 200 PERCENT DO SUSPEND;
ALTER WAREHOUSE HFC_WH_MODELS_REFRESH SET RESOURCE_MONITOR = RM_HFC_WH_MODELS_REFRESH;

-- ---- 2. run log table (owned by SYSADMIN; the role may only append + read) --
USE ROLE SECURITYADMIN;
GRANT USAGE ON DATABASE HFC_DATA TO ROLE SYSADMIN;                -- no-op if it already can
GRANT USAGE, CREATE TABLE ON SCHEMA HFC_DATA.ADMIN TO ROLE SYSADMIN;
USE ROLE SYSADMIN;
CREATE TABLE IF NOT EXISTS HFC_DATA.ADMIN.MODEL_REFRESH_LOG (
    RUN_ID          VARCHAR,
    BATCH_ID        VARCHAR,
    MODEL_ID        VARCHAR,
    MODEL_NAME      VARCHAR,
    LEVEL           VARCHAR,
    L3_CODES        VARCHAR,
    FILE_PATH       VARCHAR,
    STATUS          VARCHAR,
    TB_ROWS         NUMBER,
    LEGEND_ROWS     NUMBER,
    THROUGH_PERIOD  DATE,
    DATA_LOADED_AT  TIMESTAMP_NTZ,
    STARTED_AT      TIMESTAMP_NTZ,
    FINISHED_AT     TIMESTAMP_NTZ,
    SECONDS         NUMBER(10,1),
    USER_NAME       VARCHAR,
    MACHINE         VARCHAR,
    APP_VERSION     VARCHAR,
    MESSAGE         VARCHAR,
    DATA_HASH       VARCHAR
)
COMMENT = 'HFC-Application refresh runs (L3/L2/Meg). Written by SVC_MODELS_REFRESH_ROLE (INSERT only).';

-- HFC_DATA has database-level future grants that hand DELETE/UPDATE/TRUNCATE on
-- every new table to DATAENGINEER_ROLE and SVC_PYTHON_USAGE_ROLE. Take those
-- back here so the run log stays append-only (no-op if not granted).
USE ROLE SECURITYADMIN;
REVOKE DELETE, UPDATE, TRUNCATE ON TABLE HFC_DATA.ADMIN.MODEL_REFRESH_LOG FROM ROLE DATAENGINEER_ROLE;
REVOKE DELETE, UPDATE, TRUNCATE ON TABLE HFC_DATA.ADMIN.MODEL_REFRESH_LOG FROM ROLE SVC_PYTHON_USAGE_ROLE;

-- ---- 3. role + grants ----------------------------------------------------------
USE ROLE SECURITYADMIN;
CREATE ROLE IF NOT EXISTS SVC_MODELS_REFRESH_ROLE
    COMMENT = 'HFC-Application model refresh: read MARTS, append to ADMIN.MODEL_REFRESH_LOG. No create/alter/drop anywhere.';
GRANT ROLE SVC_MODELS_REFRESH_ROLE TO ROLE SYSADMIN;   -- admins can USE ROLE it to test

GRANT USAGE ON WAREHOUSE HFC_WH_MODELS_REFRESH TO ROLE SVC_MODELS_REFRESH_ROLE;
GRANT USAGE ON DATABASE  HFC_DATA              TO ROLE SVC_MODELS_REFRESH_ROLE;

-- MARTS: read only. MARTS already has schema-level future grants, which means
-- database-level future grants are ignored there - so these must be schema-level.
GRANT USAGE  ON SCHEMA HFC_DATA.MARTS                    TO ROLE SVC_MODELS_REFRESH_ROLE;
GRANT SELECT ON ALL TABLES    IN SCHEMA HFC_DATA.MARTS   TO ROLE SVC_MODELS_REFRESH_ROLE;
GRANT SELECT ON ALL VIEWS     IN SCHEMA HFC_DATA.MARTS   TO ROLE SVC_MODELS_REFRESH_ROLE;
GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.MARTS   TO ROLE SVC_MODELS_REFRESH_ROLE;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA HFC_DATA.MARTS   TO ROLE SVC_MODELS_REFRESH_ROLE;

-- The one write exception: append to (and read) its own log. No UPDATE/DELETE.
GRANT USAGE          ON SCHEMA HFC_DATA.ADMIN                   TO ROLE SVC_MODELS_REFRESH_ROLE;
GRANT INSERT, SELECT ON TABLE  HFC_DATA.ADMIN.MODEL_REFRESH_LOG TO ROLE SVC_MODELS_REFRESH_ROLE;

-- ---- 4. user -------------------------------------------------------------------
CREATE USER IF NOT EXISTS SVC_MODELS_REFRESH
    TYPE = SERVICE
    DEFAULT_ROLE = SVC_MODELS_REFRESH_ROLE
    DEFAULT_WAREHOUSE = HFC_WH_MODELS_REFRESH
    DEFAULT_NAMESPACE = 'HFC_DATA.MARTS'
    DEFAULT_SECONDARY_ROLES = ()
    COMMENT = 'HFC-Application model refresh (L3/L2/Meg). Read-only service login; key on Nolan''s PC (~/.snowflake/keys/SVC_MODELS_REFRESH.p8).';
ALTER USER SVC_MODELS_REFRESH SET DEFAULT_SECONDARY_ROLES = ();   -- in case it already existed
GRANT ROLE SVC_MODELS_REFRESH_ROLE TO USER SVC_MODELS_REFRESH;
ALTER USER SVC_MODELS_REFRESH SET RSA_PUBLIC_KEY = '{{RSA_PUBLIC_KEY}}';
