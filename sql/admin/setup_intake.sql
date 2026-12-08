-- =============================================================================
-- HFC-Application · intake login (files -> LANDING, INTAKE schema, tracker)
--
--   user       SVC_INTAKE          key-pair only, TYPE = SERVICE
--   role       SVC_INTAKE_ROLE     write LANDING + own the INTAKE schema.
--                                  Covers today's loader: PUT on STG_PARQUET, TRUNCATE + COPY.
--                                  Nothing in STAGING / SNAPSHOTS / CORE / MARTS.
--   warehouse  HFC_WH_INTAKE       X-Small, 60 s auto-suspend, own monitor
--
-- Not in this script yet: the reporting-tracker MERGE grant. Its location and
-- columns come from data\setup_check.csv (sections 14-22); added after that.
-- Adam's loader (SVC_PYTHON_INGESTION_ROLE / PYTHON_WH) is not touched.
--
-- DO NOT RUN THIS TEMPLATE DIRECTLY. Run:
--     .venv\Scripts\python scripts\service_login.py create all
-- (or create SVC_INTAKE). It fills in the public key and appends the checks.
-- Safe to re-run: every statement is IF NOT EXISTS / idempotent.
-- =============================================================================

-- ---- 1. warehouse + monitor ----------------------------------------------------
USE ROLE SYSADMIN;
CREATE WAREHOUSE IF NOT EXISTS HFC_WH_INTAKE
    WAREHOUSE_SIZE = XSMALL
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE
    STATEMENT_TIMEOUT_IN_SECONDS = 1800
    COMMENT = 'HFC-Application intake: files -> LANDING, INTAKE schema, reporting tracker';

-- PYTHON_WH (today's loader) used 0.53 credits in 30 days.
USE ROLE ACCOUNTADMIN;
CREATE RESOURCE MONITOR IF NOT EXISTS RM_HFC_WH_INTAKE
    WITH CREDIT_QUOTA = 5
         FREQUENCY = MONTHLY
         START_TIMESTAMP = IMMEDIATELY
    TRIGGERS ON 80 PERCENT DO NOTIFY
             ON 100 PERCENT DO NOTIFY
             ON 200 PERCENT DO SUSPEND;
ALTER WAREHOUSE HFC_WH_INTAKE SET RESOURCE_MONITOR = RM_HFC_WH_INTAKE;

-- ---- 2. role -------------------------------------------------------------------
USE ROLE SECURITYADMIN;
CREATE ROLE IF NOT EXISTS SVC_INTAKE_ROLE
    COMMENT = 'HFC-Application intake: write HFC_DATA.LANDING, owns HFC_DATA.INTAKE. No access to STAGING/SNAPSHOTS/CORE/MARTS.';
GRANT ROLE SVC_INTAKE_ROLE TO ROLE SYSADMIN;   -- admins can USE ROLE it to test

GRANT USAGE ON WAREHOUSE HFC_WH_INTAKE TO ROLE SVC_INTAKE_ROLE;
GRANT USAGE ON DATABASE  HFC_DATA      TO ROLE SVC_INTAKE_ROLE;

-- LANDING: load files and write rows (current objects; future ones below).
GRANT USAGE ON SCHEMA HFC_DATA.LANDING TO ROLE SVC_INTAKE_ROLE;
GRANT CREATE TABLE, CREATE STAGE, CREATE FILE FORMAT
      ON SCHEMA HFC_DATA.LANDING TO ROLE SVC_INTAKE_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE
      ON ALL TABLES    IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_INTAKE_ROLE;
-- Stages and file formats: skipped (and reported) rather than stopping the
-- run if one does not apply, e.g. WRITE on an external stage.
EXECUTE IMMEDIATE $$
DECLARE
    grants ARRAY DEFAULT ARRAY_CONSTRUCT(
        'GRANT READ, WRITE ON ALL STAGES IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_INTAKE_ROLE',
        'GRANT USAGE ON ALL FILE FORMATS IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_INTAKE_ROLE');
    g     VARCHAR;
    notes VARCHAR DEFAULT '';
BEGIN
    FOR i IN 0 TO ARRAY_SIZE(grants) - 1 DO
        g := GET(grants, i)::VARCHAR;
        BEGIN
            EXECUTE IMMEDIATE :g;
        EXCEPTION
            WHEN OTHER THEN notes := notes || ' | skipped: ' || g || ' (' || SQLERRM || ')';
        END;
    END FOR;
    RETURN 'LANDING stage/file-format grants done' || notes;
END;
$$;

-- Future grants in LANDING: only if LANDING already has schema-level future
-- grants. A first schema-level future grant would switch off the database-level
-- ones there, which the current loader / dbt may rely on. If skipped, re-run
-- this script after adding a LANDING table (tables intake creates itself are its own anyway).
EXECUTE IMMEDIATE $$
DECLARE
    n      INTEGER DEFAULT 0;
    grants ARRAY DEFAULT ARRAY_CONSTRUCT(
        'GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON FUTURE TABLES IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_INTAKE_ROLE',
        'GRANT READ, WRITE ON FUTURE STAGES IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_INTAKE_ROLE',
        'GRANT USAGE ON FUTURE FILE FORMATS IN SCHEMA HFC_DATA.LANDING TO ROLE SVC_INTAKE_ROLE');
    g      VARCHAR;
    notes  VARCHAR DEFAULT '';
BEGIN
    EXECUTE IMMEDIATE 'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.LANDING';
    SELECT COUNT(*) INTO :n FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
    IF (n = 0) THEN
        RETURN 'LANDING future grants for SVC_INTAKE_ROLE skipped (LANDING uses database-level future grants)';
    END IF;
    FOR i IN 0 TO ARRAY_SIZE(grants) - 1 DO
        g := GET(grants, i)::VARCHAR;
        BEGIN
            EXECUTE IMMEDIATE :g;
        EXCEPTION
            WHEN OTHER THEN notes := notes || ' | skipped: ' || g || ' (' || SQLERRM || ')';
        END;
    END FOR;
    RETURN 'LANDING future grants for SVC_INTAKE_ROLE applied' || notes;
END;
$$;

-- SYSADMIN owns new objects; make sure it can create them in HFC_DATA
-- (no-op if it already can).
GRANT USAGE, CREATE SCHEMA ON DATABASE HFC_DATA TO ROLE SYSADMIN;

-- ---- 3. INTAKE schema (owned by the intake role) -----------------------------
USE ROLE SYSADMIN;
CREATE SCHEMA IF NOT EXISTS HFC_DATA.INTAKE
    COMMENT = 'HFC-Application intake: jobs, company registry, mail triage. Append-only by convention.';
GRANT OWNERSHIP ON SCHEMA HFC_DATA.INTAKE TO ROLE SVC_INTAKE_ROLE COPY CURRENT GRANTS;

-- Keep INTAKE private. HFC_DATA's database-level future grants give
-- DATAENGINEER_ROLE and SVC_PYTHON_USAGE_ROLE every CREATE privilege on each new
-- schema and write on each new table. Take the schema privileges back, and add
-- INTAKE's own (schema-level) future grants, which switch the database-level
-- ones off inside INTAKE. Admins keep read access.
USE ROLE SECURITYADMIN;
REVOKE ALL PRIVILEGES ON SCHEMA HFC_DATA.INTAKE FROM ROLE DATAENGINEER_ROLE;
REVOKE ALL PRIVILEGES ON SCHEMA HFC_DATA.INTAKE FROM ROLE SVC_PYTHON_USAGE_ROLE;
GRANT USAGE ON SCHEMA HFC_DATA.INTAKE TO ROLE DATAENGINEER_ROLE;
GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.INTAKE TO ROLE DATAENGINEER_ROLE;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA HFC_DATA.INTAKE TO ROLE DATAENGINEER_ROLE;
GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.INTAKE TO ROLE SYSADMIN;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA HFC_DATA.INTAKE TO ROLE SYSADMIN;

-- ---- 4. user -------------------------------------------------------------------
USE ROLE SECURITYADMIN;
CREATE USER IF NOT EXISTS SVC_INTAKE
    TYPE = SERVICE
    DEFAULT_ROLE = SVC_INTAKE_ROLE
    DEFAULT_WAREHOUSE = HFC_WH_INTAKE
    DEFAULT_NAMESPACE = 'HFC_DATA.LANDING'
    DEFAULT_SECONDARY_ROLES = ()
    COMMENT = 'HFC-Application intake (files -> LANDING, INTAKE, tracker). Service login; key on Nolan''s PC (~/.snowflake/keys/SVC_INTAKE.p8).';
ALTER USER SVC_INTAKE SET DEFAULT_SECONDARY_ROLES = ();   -- in case it already existed
GRANT ROLE SVC_INTAKE_ROLE TO USER SVC_INTAKE;
ALTER USER SVC_INTAKE SET RSA_PUBLIC_KEY = '{{RSA_PUBLIC_KEY}}';
