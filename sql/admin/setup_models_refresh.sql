-- =============================================================================
-- HFC-Application · model-refresh login (L3 / L2 / The Meg)
--
--   user       SVC_MODELS_REFRESH        key-pair only, TYPE = SERVICE
--   role       SVC_MODELS_REFRESH_ROLE   SELECT on HFC_DATA.MARTS, nothing else,
--                                       except INSERT + SELECT on its own run log
--   warehouse  HFC_WH_MODELS_REFRESH            X-Small, 60 s auto-suspend, own monitor
--
-- The role cannot create, change or drop anything. The marts stay owned by
-- SVC_DBT_ROLE; this role only reads them.
--
-- DO NOT RUN THIS TEMPLATE DIRECTLY. Run:
--     .venv\Scripts\python scripts\service_login.py create SVC_MODELS_REFRESH
-- It makes the key and writes data\setup_SVC_MODELS_REFRESH_READY.sql with the
-- public key filled in (and copies it to the clipboard). Paste that into a
-- Snowsight worksheet, Run All as ACCOUNTADMIN, download the last result as CSV.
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

-- ---- 3. role + grants ----------------------------------------------------------
USE ROLE SECURITYADMIN;
CREATE ROLE IF NOT EXISTS SVC_MODELS_REFRESH_ROLE
    COMMENT = 'HFC-Application model refresh: read MARTS, append to ADMIN.MODEL_REFRESH_LOG. No create/alter/drop anywhere.';
GRANT ROLE SVC_MODELS_REFRESH_ROLE TO ROLE SYSADMIN;   -- admins can USE ROLE it to test

GRANT USAGE ON WAREHOUSE HFC_WH_MODELS_REFRESH            TO ROLE SVC_MODELS_REFRESH_ROLE;
GRANT USAGE ON DATABASE  HFC_DATA                 TO ROLE SVC_MODELS_REFRESH_ROLE;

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
    COMMENT = 'HFC-Application model refresh (L3/L2/Meg). Read-only service login; key on Nolan''s PC.';
ALTER USER SVC_MODELS_REFRESH SET DEFAULT_SECONDARY_ROLES = ();   -- in case it already existed
GRANT ROLE SVC_MODELS_REFRESH_ROLE TO USER SVC_MODELS_REFRESH;
ALTER USER SVC_MODELS_REFRESH SET RSA_PUBLIC_KEY = '{{RSA_PUBLIC_KEY}}';

-- =============================================================================
-- 5. Read-only checks: proves the setup, and gathers what the intake design
--    needs (the existing Python ingestion login and the tracker's location).
-- =============================================================================
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE HFC_WH_MODELS_REFRESH;
USE SCHEMA HFC_DATA.PUBLIC;

CREATE OR REPLACE TEMPORARY TABLE ACCESS_AUDIT (SEQ NUMBER, SECTION VARCHAR, DETAIL VARIANT);

EXECUTE IMMEDIATE $$
DECLARE
    checks ARRAY DEFAULT ARRAY_CONSTRUCT(
        -- new login, as built
        ARRAY_CONSTRUCT('01 grants TO SVC_MODELS_REFRESH_ROLE',   'SHOW GRANTS TO ROLE SVC_MODELS_REFRESH_ROLE'),
        ARRAY_CONSTRUCT('02 grants TO user SVC_MODELS_REFRESH',   'SHOW GRANTS TO USER SVC_MODELS_REFRESH'),
        ARRAY_CONSTRUCT('03 user SVC_MODELS_REFRESH',             'SHOW USERS LIKE ''SVC_MODELS_REFRESH'''),
        ARRAY_CONSTRUCT('04 warehouse HFC_WH_MODELS_REFRESH',            'SHOW WAREHOUSES LIKE ''HFC_WH_MODELS_REFRESH'''),
        -- existing intake-side logins (for the intake design)
        ARRAY_CONSTRUCT('10 grants TO SVC_PYTHON_INGESTION_ROLE','SHOW GRANTS TO ROLE SVC_PYTHON_INGESTION_ROLE'),
        ARRAY_CONSTRUCT('11 who holds SVC_PYTHON_INGESTION_ROLE','SHOW GRANTS OF ROLE SVC_PYTHON_INGESTION_ROLE'),
        ARRAY_CONSTRUCT('12 grants TO SVC_PYTHON_USAGE_ROLE',    'SHOW GRANTS TO ROLE SVC_PYTHON_USAGE_ROLE'),
        ARRAY_CONSTRUCT('13 who holds SVC_PYTHON_USAGE_ROLE',    'SHOW GRANTS OF ROLE SVC_PYTHON_USAGE_ROLE'),
        ARRAY_CONSTRUCT('14 grants TO RL_REPORTING_TRACKER_APP', 'SHOW GRANTS TO ROLE RL_REPORTING_TRACKER_APP'),
        ARRAY_CONSTRUCT('15 who holds RL_REPORTING_TRACKER_APP', 'SHOW GRANTS OF ROLE RL_REPORTING_TRACKER_APP'),
        ARRAY_CONSTRUCT('16 all users',                          'SHOW USERS'),
        ARRAY_CONSTRUCT('17 LANDING objects (owners)',           'SHOW OBJECTS IN SCHEMA HFC_DATA.LANDING'),
        ARRAY_CONSTRUCT('18 LANDING stages',                     'SHOW STAGES IN SCHEMA HFC_DATA.LANDING'),
        ARRAY_CONSTRUCT('19 future grants in LANDING',           'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.LANDING'),
        ARRAY_CONSTRUCT('20 schemas in HFC_INTERNAL',            'SHOW SCHEMAS IN DATABASE HFC_INTERNAL'),
        ARRAY_CONSTRUCT('21 query mix, ingestion + python roles (60d)',
            'SELECT user_name, role_name, warehouse_name, query_type,
                    COUNT(*) AS queries, MIN(start_time) AS first_seen, MAX(start_time) AS last_seen
               FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY
              WHERE start_time >= DATEADD(day, -60, CURRENT_TIMESTAMP())
                AND (role_name IN (''SVC_PYTHON_INGESTION_ROLE'', ''SVC_PYTHON_USAGE_ROLE'', ''RL_REPORTING_TRACKER_APP'')
                     OR warehouse_name IN (''PYTHON_WH'', ''PYTHON_USAGE_WH'', ''WH_REPORTING_TRACKER_APP''))
              GROUP BY 1, 2, 3, 4
              ORDER BY queries DESC'),
        ARRAY_CONSTRUCT('22 tables written by those roles (60d)',
            'SELECT DISTINCT q.role_name, o.value:objectName::VARCHAR AS object_name
               FROM SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY a
               JOIN SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY q ON q.query_id = a.query_id,
                    LATERAL FLATTEN(a.objects_modified) o
              WHERE a.query_start_time >= DATEADD(day, -60, CURRENT_TIMESTAMP())
                AND q.start_time >= DATEADD(day, -60, CURRENT_TIMESTAMP())
                AND q.role_name IN (''SVC_PYTHON_INGESTION_ROLE'', ''SVC_PYTHON_USAGE_ROLE'', ''RL_REPORTING_TRACKER_APP'')
              ORDER BY 1, 2')
    );
    label VARCHAR;
    stmt  VARCHAR;
    err   VARCHAR;
BEGIN
    FOR i IN 0 TO ARRAY_SIZE(checks) - 1 DO
        label := GET(GET(checks, i), 0)::VARCHAR;
        stmt  := GET(GET(checks, i), 1)::VARCHAR;
        BEGIN
            EXECUTE IMMEDIATE :stmt;
            INSERT INTO ACCESS_AUDIT
                SELECT :i, :label, OBJECT_CONSTRUCT(*)
                  FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
        EXCEPTION
            WHEN OTHER THEN
                err := SQLERRM;
                INSERT INTO ACCESS_AUDIT SELECT :i, :label, OBJECT_CONSTRUCT('error', :err);
        END;
    END FOR;
    RETURN 'checks complete';
END;
$$;

-- Download this result as CSV to data\setup_check.csv
SELECT SEQ, SECTION, DETAIL FROM ACCESS_AUDIT ORDER BY SEQ;
