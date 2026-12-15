-- =============================================================================
-- HFC-Application · intake shadow landing schema  HFC_DATA.LANDING_APP
--
-- While the hfc_dbt pipeline is still the system of record, the app's intake loads
-- here instead of HFC_DATA.LANDING, then compares the two (INTAKE.LOAD_PARITY).
-- Nothing here touches LANDING, its stage, the old loader (SVC_INGESTION) or dbt (SVC_DBT).
--
--   owner      SVC_INTAKE_ROLE    creates its tables (LIKE their LANDING twins) and its stage
--   readers    DATAENGINEER_ROLE, SYSADMIN (you, to look); SVC_TRANSFORM_ROLE (dbt proof run, next step)
--
-- Run once in Snowsight as ACCOUNTADMIN with "Run All" (the USE ROLE lines must apply).
-- Safe to re-run. At cutover intake switches to LANDING and this schema is dropped
-- through the clean-up review (Snowflake Access Model.md, step 6).
-- =============================================================================

USE ROLE SYSADMIN;
CREATE SCHEMA IF NOT EXISTS HFC_DATA.LANDING_APP
    COMMENT = 'HFC-Application intake shadow of LANDING (parallel run while hfc_dbt is still live). Owned by SVC_INTAKE_ROLE.';
GRANT OWNERSHIP ON SCHEMA HFC_DATA.LANDING_APP TO ROLE SVC_INTAKE_ROLE COPY CURRENT GRANTS;

-- Keep it private, same as INTAKE: HFC_DATA's database-level future grants hand
-- DATAENGINEER_ROLE and SVC_PYTHON_USAGE_ROLE CREATE / write on every new schema and table.
-- Take the schema privileges back; schema-level future grants below switch the
-- database-level ones off inside LANDING_APP.
USE ROLE SECURITYADMIN;
REVOKE ALL PRIVILEGES ON SCHEMA HFC_DATA.LANDING_APP FROM ROLE DATAENGINEER_ROLE;
REVOKE ALL PRIVILEGES ON SCHEMA HFC_DATA.LANDING_APP FROM ROLE SVC_PYTHON_USAGE_ROLE;

GRANT USAGE  ON SCHEMA HFC_DATA.LANDING_APP                 TO ROLE DATAENGINEER_ROLE;
GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.LANDING_APP TO ROLE DATAENGINEER_ROLE;
GRANT USAGE  ON SCHEMA HFC_DATA.LANDING_APP                 TO ROLE SYSADMIN;
GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.LANDING_APP TO ROLE SYSADMIN;
-- dbt (SVC_TRANSFORM) will read the shadow tables in the side-by-side dbt run.
GRANT USAGE  ON SCHEMA HFC_DATA.LANDING_APP                 TO ROLE SVC_TRANSFORM_ROLE;
GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.LANDING_APP TO ROLE SVC_TRANSFORM_ROLE;
-- (re-run safe: also covers tables already created)
GRANT SELECT ON ALL TABLES IN SCHEMA HFC_DATA.LANDING_APP TO ROLE DATAENGINEER_ROLE;
GRANT SELECT ON ALL TABLES IN SCHEMA HFC_DATA.LANDING_APP TO ROLE SYSADMIN;
GRANT SELECT ON ALL TABLES IN SCHEMA HFC_DATA.LANDING_APP TO ROLE SVC_TRANSFORM_ROLE;

-- ---- checks (read-only) ---------------------------------------------------------
SHOW SCHEMAS LIKE 'LANDING_APP' IN DATABASE HFC_DATA;      -- owner = SVC_INTAKE_ROLE
SHOW GRANTS ON SCHEMA HFC_DATA.LANDING_APP;                 -- no DATAENGINEER / SVC_PYTHON_USAGE CREATE rights
SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.LANDING_APP;          -- SELECT for DATAENGINEER, SYSADMIN, SVC_TRANSFORM
