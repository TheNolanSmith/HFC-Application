-- =============================================================================
-- HFC-Application · one-time follow-up to the 8 Dec 2026 login build.
-- Run once in Snowsight as ACCOUNTADMIN (Run All). Safe to re-run.
-- The same fixes are now in the setup templates, so future runs need none of this.
--
--   1. SYSADMIN owns the new warehouses and the run log (build standard)
--   2. Run log is append-only (no DELETE/UPDATE/TRUNCATE for other roles)
--   3. INTAKE schema is private (only intake writes; admins read)
--   4. Last result: the reporting tracker's tables/columns and who writes them,
--      for the intake tracker grant. Download it as CSV.
-- =============================================================================
USE ROLE ACCOUNTADMIN;

-- ---- 1. ownership ------------------------------------------------------------
GRANT OWNERSHIP ON WAREHOUSE HFC_WH_INTAKE    TO ROLE SYSADMIN COPY CURRENT GRANTS;
GRANT OWNERSHIP ON WAREHOUSE HFC_WH_TRANSFORM TO ROLE SYSADMIN COPY CURRENT GRANTS;
GRANT OWNERSHIP ON TABLE HFC_DATA.ADMIN.MODEL_REFRESH_LOG TO ROLE SYSADMIN COPY CURRENT GRANTS;

-- ---- 2. run log append-only --------------------------------------------------
REVOKE DELETE, UPDATE, TRUNCATE ON TABLE HFC_DATA.ADMIN.MODEL_REFRESH_LOG FROM ROLE DATAENGINEER_ROLE;
REVOKE DELETE, UPDATE, TRUNCATE ON TABLE HFC_DATA.ADMIN.MODEL_REFRESH_LOG FROM ROLE SVC_PYTHON_USAGE_ROLE;

-- ---- 3. INTAKE private -------------------------------------------------------
REVOKE ALL PRIVILEGES ON SCHEMA HFC_DATA.INTAKE FROM ROLE DATAENGINEER_ROLE;
REVOKE ALL PRIVILEGES ON SCHEMA HFC_DATA.INTAKE FROM ROLE SVC_PYTHON_USAGE_ROLE;
GRANT USAGE ON SCHEMA HFC_DATA.INTAKE TO ROLE DATAENGINEER_ROLE;
GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.INTAKE TO ROLE DATAENGINEER_ROLE;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA HFC_DATA.INTAKE TO ROLE DATAENGINEER_ROLE;
GRANT SELECT ON FUTURE TABLES IN SCHEMA HFC_DATA.INTAKE TO ROLE SYSADMIN;
GRANT SELECT ON FUTURE VIEWS  IN SCHEMA HFC_DATA.INTAKE TO ROLE SYSADMIN;

-- ---- 4. the reporting tracker (read-only) ----------------------------------
USE WAREHOUSE HFC_WH_MODELS_REFRESH;
SELECT 'object' AS KIND,
       t.TABLE_NAME AS NAME,
       OBJECT_CONSTRUCT('type', t.TABLE_TYPE, 'owner', t.TABLE_OWNER, 'rows', t.ROW_COUNT,
                        'column', c.COLUMN_NAME, 'data_type', c.DATA_TYPE,
                        'position', c.ORDINAL_POSITION, 'comment', c.COMMENT) AS DETAIL
  FROM HFC_INTERNAL.INFORMATION_SCHEMA.TABLES t
  JOIN HFC_INTERNAL.INFORMATION_SCHEMA.COLUMNS c
    ON c.TABLE_SCHEMA = t.TABLE_SCHEMA AND c.TABLE_NAME = t.TABLE_NAME
 WHERE t.TABLE_SCHEMA = 'REPORTING_TRACKER'
UNION ALL
SELECT 'writes (90d)',
       QUERY_TYPE,
       OBJECT_CONSTRUCT('user', USER_NAME, 'role', ROLE_NAME, 'queries', COUNT(*),
                        'last_seen', MAX(START_TIME), 'sample', ANY_VALUE(LEFT(QUERY_TEXT, 300)))
  FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY
 WHERE START_TIME >= DATEADD(day, -90, CURRENT_TIMESTAMP())
   AND QUERY_TEXT ILIKE '%REPORTING_TRACKER%'
   AND QUERY_TYPE IN ('INSERT', 'UPDATE', 'MERGE', 'DELETE', 'TRUNCATE_TABLE', 'CREATE_TABLE', 'CREATE_TABLE_AS_SELECT', 'COPY')
 GROUP BY QUERY_TYPE, USER_NAME, ROLE_NAME
ORDER BY 1, 2;
