-- =============================================================================
-- HFC-Application · transform login (dbt: LANDING -> STAGING -> SNAPSHOTS ->
-- CORE -> MARTS)
--
--   user       SVC_TRANSFORM          key-pair only, TYPE = SERVICE
--   role       SVC_TRANSFORM_ROLE     read LANDING; create in the dbt schemas
--   warehouse  HFC_WH_TRANSFORM       X-Small, 60 s auto-suspend, own monitor
--
-- This builds the login only. dbt keeps running as SVC_DBT, and SVC_DBT_ROLE
-- keeps owning every dbt-built object, until the planned cutover (Snowflake
-- Access Model, plan step 3): ownership transfer COPY CURRENT GRANTS, swap of
-- the schema-level future ownership grants, new hfc_dbt target, one dbt run,
-- then SVC_DBT disabled. The cutover is a separate script, built from the
-- checks this run produces (sections 30-38).
--
-- DO NOT RUN THIS TEMPLATE DIRECTLY. Run:
--     .venv\Scripts\python scripts\service_login.py create all
-- (or create SVC_TRANSFORM). It fills in the public key and appends the checks.
-- Safe to re-run: every statement is IF NOT EXISTS / idempotent.
-- =============================================================================

-- ---- 1. warehouse + monitor ----------------------------------------------------
USE ROLE SYSADMIN;
CREATE WAREHOUSE IF NOT EXISTS HFC_WH_TRANSFORM
    WAREHOUSE_SIZE = XSMALL
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE
    STATEMENT_TIMEOUT_IN_SECONDS = 3600
    COMMENT = 'HFC-Application transform: dbt LANDING -> STAGING -> SNAPSHOTS -> CORE -> MARTS';

-- HFC_WH_DBT (today's dbt warehouse) used 1.85 credits in 30 days.
USE ROLE ACCOUNTADMIN;
CREATE RESOURCE MONITOR IF NOT EXISTS RM_HFC_WH_TRANSFORM
    WITH CREDIT_QUOTA = 10
         FREQUENCY = MONTHLY
         START_TIMESTAMP = IMMEDIATELY
    TRIGGERS ON 80 PERCENT DO NOTIFY
             ON 100 PERCENT DO NOTIFY
             ON 200 PERCENT DO SUSPEND;
ALTER WAREHOUSE HFC_WH_TRANSFORM SET RESOURCE_MONITOR = RM_HFC_WH_TRANSFORM;

-- ---- 2. role -------------------------------------------------------------------
USE ROLE SECURITYADMIN;
CREATE ROLE IF NOT EXISTS SVC_TRANSFORM_ROLE
    COMMENT = 'HFC-Application transform (dbt): read LANDING, build STAGING/SNAPSHOTS/CORE/MARTS.';
GRANT ROLE SVC_TRANSFORM_ROLE TO ROLE SYSADMIN;   -- admins can USE ROLE it to test

GRANT USAGE ON WAREHOUSE HFC_WH_TRANSFORM TO ROLE SVC_TRANSFORM_ROLE;
GRANT USAGE ON DATABASE  HFC_DATA         TO ROLE SVC_TRANSFORM_ROLE;

-- LANDING: read only (current objects; future ones below).
GRANT USAGE  ON SCHEMA HFC_DATA.LANDING                  TO ROLE SVC_TRANSFORM_ROLE;
GRANT SELECT ON ALL TABLES    IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_TRANSFORM_ROLE;
GRANT SELECT ON ALL VIEWS     IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_TRANSFORM_ROLE;

-- Future grants in LANDING: only if LANDING already has schema-level future
-- grants. A first schema-level future grant would switch off the database-level
-- ones there, which the current loader / dbt may rely on. If skipped, re-run
-- this script after adding a LANDING table (so the new table is readable).
EXECUTE IMMEDIATE $$
DECLARE
    n      INTEGER DEFAULT 0;
    grants ARRAY DEFAULT ARRAY_CONSTRUCT(
        'GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_TRANSFORM_ROLE',
        'GRANT SELECT ON FUTURE VIEWS IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_TRANSFORM_ROLE');
    g      VARCHAR;
    notes  VARCHAR DEFAULT '';
BEGIN
    EXECUTE IMMEDIATE 'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.LANDING';
    SELECT COUNT(*) INTO :n FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
    IF (n = 0) THEN
        RETURN 'LANDING future grants for SVC_TRANSFORM_ROLE skipped (LANDING uses database-level future grants)';
    END IF;
    FOR i IN 0 TO ARRAY_SIZE(grants) - 1 DO
        g := GET(grants, i)::VARCHAR;
        BEGIN
            EXECUTE IMMEDIATE :g;
        EXCEPTION
            WHEN OTHER THEN notes := notes || ' | skipped: ' || g || ' (' || SQLERRM || ')';
        END;
    END FOR;
    RETURN 'LANDING future grants for SVC_TRANSFORM_ROLE applied' || notes;
END;
$$;

-- dbt schemas: may create tables and views. Ownership of the existing objects
-- moves at cutover, not here. Skips a schema that does not exist (the test
-- audit schema has been written both DBT_TEST__AUDIT and DBT_TEST_AUDIT).
EXECUTE IMMEDIATE $$
DECLARE
    schemas ARRAY DEFAULT ARRAY_CONSTRUCT('STAGING', 'SNAPSHOTS', 'CORE', 'MARTS',
                                          'DBT_TEST__AUDIT', 'DBT_TEST_AUDIT');
    s    VARCHAR;
    stmt VARCHAR;
    done VARCHAR DEFAULT '';
BEGIN
    FOR i IN 0 TO ARRAY_SIZE(schemas) - 1 DO
        s := GET(schemas, i)::VARCHAR;
        stmt := 'GRANT USAGE, CREATE TABLE, CREATE VIEW ON SCHEMA HFC_DATA.' || s || ' TO ROLE SVC_TRANSFORM_ROLE';
        BEGIN
            EXECUTE IMMEDIATE :stmt;
            done := done || s || ' ';
        EXCEPTION
            WHEN OTHER THEN done := done || '(' || s || ' skipped) ';
        END;
    END FOR;
    RETURN 'dbt schema grants: ' || done;
END;
$$;

-- ---- 3. user -------------------------------------------------------------------
CREATE USER IF NOT EXISTS SVC_TRANSFORM
    TYPE = SERVICE
    DEFAULT_ROLE = SVC_TRANSFORM_ROLE
    DEFAULT_WAREHOUSE = HFC_WH_TRANSFORM
    DEFAULT_NAMESPACE = 'HFC_DATA.STAGING'
    DEFAULT_SECONDARY_ROLES = ()
    COMMENT = 'HFC-Application transform (dbt). Service login; key on Nolan''s PC (~/.snowflake/keys/SVC_TRANSFORM.p8). Not in use until the dbt cutover.';
ALTER USER SVC_TRANSFORM SET DEFAULT_SECONDARY_ROLES = ();   -- in case it already existed
GRANT ROLE SVC_TRANSFORM_ROLE TO USER SVC_TRANSFORM;
ALTER USER SVC_TRANSFORM SET RSA_PUBLIC_KEY = '{{RSA_PUBLIC_KEY}}';
