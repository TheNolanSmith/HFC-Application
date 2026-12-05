-- =============================================================================
-- HFC-Application · Snowflake access audit (read-only)
-- What the app signs in as (via dbt profile hfc_dbt):
--     user SVC_DBT · role SVC_DBT_ROLE · warehouse HFC_WH_DBT
--
-- HOW TO RUN (one touch):
--   1. Snowsight > new SQL worksheet > paste this whole file.
--   2. Run All (Ctrl+Shift+Enter). It needs ACCOUNTADMIN (or SECURITYADMIN +
--      IMPORTED PRIVILEGES on SNOWFLAKE for the usage sections).
--   3. Download the final result as CSV to:
--        C:\Users\nsmith\Documents\HFC-Application\data\access_audit.csv
--      (data\ is git-ignored, so the grant listing never gets committed.)
--
-- Changes nothing: only SHOW / SELECT. The temporary table goes away when
-- the worksheet session ends.
-- =============================================================================

USE ROLE ACCOUNTADMIN;
USE WAREHOUSE HFC_WH_DBT;          -- any warehouse ACCOUNTADMIN can use is fine
USE SCHEMA HFC_DATA.PUBLIC;

CREATE OR REPLACE TEMPORARY TABLE ACCESS_AUDIT (
    SEQ      NUMBER,
    SECTION  VARCHAR,
    DETAIL   VARIANT
);

EXECUTE IMMEDIATE $$
DECLARE
    checks ARRAY DEFAULT ARRAY_CONSTRUCT(
        -- ---- the role ---------------------------------------------------------
        ARRAY_CONSTRUCT('01 grants TO role SVC_DBT_ROLE',      'SHOW GRANTS TO ROLE SVC_DBT_ROLE'),
        ARRAY_CONSTRUCT('02 who holds SVC_DBT_ROLE',           'SHOW GRANTS OF ROLE SVC_DBT_ROLE'),
        -- ---- the user ---------------------------------------------------------
        ARRAY_CONSTRUCT('03 grants TO user SVC_DBT',           'SHOW GRANTS TO USER SVC_DBT'),
        ARRAY_CONSTRUCT('04 user SVC_DBT properties',          'SHOW USERS LIKE ''SVC_DBT'''),
        -- ---- the warehouse ----------------------------------------------------
        ARRAY_CONSTRUCT('05 all warehouses',                   'SHOW WAREHOUSES'),
        ARRAY_CONSTRUCT('06 grants ON warehouse HFC_WH_DBT',   'SHOW GRANTS ON WAREHOUSE HFC_WH_DBT'),
        ARRAY_CONSTRUCT('07 resource monitors',                'SHOW RESOURCE MONITORS'),
        -- ---- the wider setup --------------------------------------------------
        ARRAY_CONSTRUCT('08 all roles',                        'SHOW ROLES'),
        ARRAY_CONSTRUCT('09 databases',                        'SHOW DATABASES'),
        ARRAY_CONSTRUCT('10 schemas in HFC_DATA',              'SHOW SCHEMAS IN DATABASE HFC_DATA'),
        ARRAY_CONSTRUCT('11 grants ON database HFC_DATA',      'SHOW GRANTS ON DATABASE HFC_DATA'),
        ARRAY_CONSTRUCT('12 grants ON schema MARTS',           'SHOW GRANTS ON SCHEMA HFC_DATA.MARTS'),
        ARRAY_CONSTRUCT('13 grants ON schema CORE',            'SHOW GRANTS ON SCHEMA HFC_DATA.CORE'),
        ARRAY_CONSTRUCT('14 grants ON schema ADMIN',           'SHOW GRANTS ON SCHEMA HFC_DATA.ADMIN'),
        ARRAY_CONSTRUCT('15 future grants in HFC_DATA',        'SHOW FUTURE GRANTS IN DATABASE HFC_DATA'),
        ARRAY_CONSTRUCT('16 future grants in MARTS',           'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.MARTS'),
        ARRAY_CONSTRUCT('17 future grants in CORE',            'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.CORE'),
        ARRAY_CONSTRUCT('18 objects in MARTS (owners)',        'SHOW OBJECTS IN SCHEMA HFC_DATA.MARTS'),
        -- ---- who actually uses it (last 30 days) ------------------------------
        ARRAY_CONSTRUCT('19 query mix on role/user/warehouse',
            'SELECT user_name, role_name, warehouse_name, query_type,
                    COUNT(*) AS queries,
                    ROUND(SUM(total_elapsed_time) / 60000, 1) AS minutes,
                    MIN(start_time) AS first_seen, MAX(start_time) AS last_seen
               FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY
              WHERE start_time >= DATEADD(day, -30, CURRENT_TIMESTAMP())
                AND (warehouse_name = ''HFC_WH_DBT'' OR role_name = ''SVC_DBT_ROLE'' OR user_name = ''SVC_DBT'')
              GROUP BY 1, 2, 3, 4
              ORDER BY queries DESC'),
        ARRAY_CONSTRUCT('20 HFC_WH_DBT load by hour (CT)',
            'SELECT HOUR(CONVERT_TIMEZONE(''America/Chicago'', start_time)) AS hour_ct,
                    user_name, COUNT(*) AS queries,
                    ROUND(SUM(total_elapsed_time) / 60000, 1) AS minutes,
                    ROUND(AVG(queued_overload_time) / 1000, 1) AS avg_queued_sec
               FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY
              WHERE start_time >= DATEADD(day, -30, CURRENT_TIMESTAMP())
                AND warehouse_name = ''HFC_WH_DBT''
              GROUP BY 1, 2
              ORDER BY 1, 2'),
        ARRAY_CONSTRUCT('21 SVC_DBT logins by client',
            'SELECT reported_client_type, reported_client_version, client_ip,
                    first_authentication_factor, is_success,
                    COUNT(*) AS logins, MIN(event_timestamp) AS first_seen, MAX(event_timestamp) AS last_seen
               FROM SNOWFLAKE.ACCOUNT_USAGE.LOGIN_HISTORY
              WHERE event_timestamp >= DATEADD(day, -30, CURRENT_TIMESTAMP())
                AND user_name = ''SVC_DBT''
              GROUP BY 1, 2, 3, 4, 5
              ORDER BY logins DESC'),
        ARRAY_CONSTRUCT('22 credits by warehouse (30d)',
            'SELECT warehouse_name, ROUND(SUM(credits_used), 2) AS credits_30d
               FROM SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY
              WHERE start_time >= DATEADD(day, -30, CURRENT_TIMESTAMP())
              GROUP BY 1
              ORDER BY 2 DESC')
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
    RETURN 'audit complete';
END;
$$;

-- ---- the one result to download as CSV --------------------------------------
SELECT SEQ, SECTION, DETAIL
  FROM ACCESS_AUDIT
 ORDER BY SEQ;
