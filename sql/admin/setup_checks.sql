-- =============================================================================
-- HFC-Application · read-only checks, appended by service_login.py create to
-- every setup run. Changes nothing. One result set; download it as CSV to
-- data\setup_check.csv.
--
--   01-15  the three logins as built (missing ones show an error row)
--   20-32  intake design: today's loader, LANDING, the reporting tracker
--   40-48  transform cutover: dbt schemas, owners, future grants, where dbt runs
-- =============================================================================
USE ROLE ACCOUNTADMIN;
USE WAREHOUSE {{CHECK_WAREHOUSE}};   -- filled in by service_login.py: a warehouse this run created
USE SCHEMA HFC_DATA.PUBLIC;

CREATE OR REPLACE TEMPORARY TABLE ACCESS_AUDIT (SEQ NUMBER, SECTION VARCHAR, DETAIL VARIANT);

EXECUTE IMMEDIATE $$
DECLARE
    checks ARRAY DEFAULT ARRAY_CONSTRUCT(
        -- the new logins
        ARRAY_CONSTRUCT('01 grants TO SVC_MODELS_REFRESH_ROLE', 'SHOW GRANTS TO ROLE SVC_MODELS_REFRESH_ROLE'),
        ARRAY_CONSTRUCT('02 grants TO user SVC_MODELS_REFRESH', 'SHOW GRANTS TO USER SVC_MODELS_REFRESH'),
        ARRAY_CONSTRUCT('03 user SVC_MODELS_REFRESH',           'SHOW USERS LIKE ''SVC_MODELS_REFRESH'''),
        ARRAY_CONSTRUCT('04 grants TO SVC_INTAKE_ROLE',         'SHOW GRANTS TO ROLE SVC_INTAKE_ROLE'),
        ARRAY_CONSTRUCT('05 grants TO user SVC_INTAKE',         'SHOW GRANTS TO USER SVC_INTAKE'),
        ARRAY_CONSTRUCT('06 user SVC_INTAKE',                   'SHOW USERS LIKE ''SVC_INTAKE'''),
        ARRAY_CONSTRUCT('07 future grants TO SVC_INTAKE_ROLE',  'SHOW FUTURE GRANTS TO ROLE SVC_INTAKE_ROLE'),
        ARRAY_CONSTRUCT('08 grants TO SVC_TRANSFORM_ROLE',      'SHOW GRANTS TO ROLE SVC_TRANSFORM_ROLE'),
        ARRAY_CONSTRUCT('09 grants TO user SVC_TRANSFORM',      'SHOW GRANTS TO USER SVC_TRANSFORM'),
        ARRAY_CONSTRUCT('10 user SVC_TRANSFORM',                'SHOW USERS LIKE ''SVC_TRANSFORM'''),
        ARRAY_CONSTRUCT('11 future grants TO SVC_TRANSFORM_ROLE','SHOW FUTURE GRANTS TO ROLE SVC_TRANSFORM_ROLE'),
        ARRAY_CONSTRUCT('12 warehouses HFC_WH_*',               'SHOW WAREHOUSES LIKE ''HFC_WH_%'''),
        ARRAY_CONSTRUCT('13 resource monitors',                 'SHOW RESOURCE MONITORS'),
        ARRAY_CONSTRUCT('14 INTAKE schema',                     'SHOW SCHEMAS LIKE ''INTAKE'' IN DATABASE HFC_DATA'),
        ARRAY_CONSTRUCT('15 grants ON MODEL_REFRESH_LOG',       'SHOW GRANTS ON TABLE HFC_DATA.ADMIN.MODEL_REFRESH_LOG'),
        -- intake design: today's loader, LANDING, the tracker
        ARRAY_CONSTRUCT('20 grants TO SVC_PYTHON_INGESTION_ROLE','SHOW GRANTS TO ROLE SVC_PYTHON_INGESTION_ROLE'),
        ARRAY_CONSTRUCT('21 who holds SVC_PYTHON_INGESTION_ROLE','SHOW GRANTS OF ROLE SVC_PYTHON_INGESTION_ROLE'),
        ARRAY_CONSTRUCT('22 grants TO SVC_PYTHON_USAGE_ROLE',    'SHOW GRANTS TO ROLE SVC_PYTHON_USAGE_ROLE'),
        ARRAY_CONSTRUCT('23 who holds SVC_PYTHON_USAGE_ROLE',    'SHOW GRANTS OF ROLE SVC_PYTHON_USAGE_ROLE'),
        ARRAY_CONSTRUCT('24 grants TO RL_REPORTING_TRACKER_APP', 'SHOW GRANTS TO ROLE RL_REPORTING_TRACKER_APP'),
        ARRAY_CONSTRUCT('25 who holds RL_REPORTING_TRACKER_APP', 'SHOW GRANTS OF ROLE RL_REPORTING_TRACKER_APP'),
        ARRAY_CONSTRUCT('26 all users',                          'SHOW USERS'),
        ARRAY_CONSTRUCT('27 LANDING objects (owners)',           'SHOW OBJECTS IN SCHEMA HFC_DATA.LANDING'),
        ARRAY_CONSTRUCT('28 LANDING stages',                     'SHOW STAGES IN SCHEMA HFC_DATA.LANDING'),
        ARRAY_CONSTRUCT('29 future grants in LANDING',           'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.LANDING'),
        ARRAY_CONSTRUCT('30 schemas in HFC_INTERNAL',            'SHOW SCHEMAS IN DATABASE HFC_INTERNAL'),
        ARRAY_CONSTRUCT('31 query mix, ingestion + python roles (60d)',
            'SELECT user_name, role_name, warehouse_name, query_type,
                    COUNT(*) AS queries, MIN(start_time) AS first_seen, MAX(start_time) AS last_seen
               FROM SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY
              WHERE start_time >= DATEADD(day, -60, CURRENT_TIMESTAMP())
                AND (role_name IN (''SVC_PYTHON_INGESTION_ROLE'', ''SVC_PYTHON_USAGE_ROLE'', ''RL_REPORTING_TRACKER_APP'')
                     OR warehouse_name IN (''PYTHON_WH'', ''PYTHON_USAGE_WH'', ''WH_REPORTING_TRACKER_APP''))
              GROUP BY 1, 2, 3, 4
              ORDER BY queries DESC'),
        ARRAY_CONSTRUCT('32 tables written by those roles (60d)',
            'SELECT DISTINCT q.role_name, o.value:objectName::VARCHAR AS object_name
               FROM SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY a
               JOIN SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY q ON q.query_id = a.query_id,
                    LATERAL FLATTEN(a.objects_modified) o
              WHERE a.query_start_time >= DATEADD(day, -60, CURRENT_TIMESTAMP())
                AND q.start_time >= DATEADD(day, -60, CURRENT_TIMESTAMP())
                AND q.role_name IN (''SVC_PYTHON_INGESTION_ROLE'', ''SVC_PYTHON_USAGE_ROLE'', ''RL_REPORTING_TRACKER_APP'')
              ORDER BY 1, 2'),
        -- transform cutover: what moves, and where dbt runs today
        ARRAY_CONSTRUCT('40 schemas in HFC_DATA',                'SHOW SCHEMAS IN DATABASE HFC_DATA'),
        ARRAY_CONSTRUCT('41 future grants in STAGING',           'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.STAGING'),
        ARRAY_CONSTRUCT('42 future grants in SNAPSHOTS',         'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.SNAPSHOTS'),
        ARRAY_CONSTRUCT('43 future grants in CORE',              'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.CORE'),
        ARRAY_CONSTRUCT('44 future grants in MARTS',             'SHOW FUTURE GRANTS IN SCHEMA HFC_DATA.MARTS'),
        ARRAY_CONSTRUCT('45 future grants in HFC_DATA (db level)','SHOW FUTURE GRANTS IN DATABASE HFC_DATA'),
        ARRAY_CONSTRUCT('46 objects in dbt schemas (owners)',
            'SELECT table_schema, table_name, table_type, table_owner
               FROM HFC_DATA.INFORMATION_SCHEMA.TABLES
              WHERE table_schema IN (''STAGING'', ''SNAPSHOTS'', ''CORE'', ''MARTS'', ''DBT_TEST__AUDIT'', ''DBT_TEST_AUDIT'')
              ORDER BY 1, 2'),
        ARRAY_CONSTRUCT('47 SVC_DBT logins by client (30d)',
            'SELECT client_ip, reported_client_type, reported_client_version, is_success,
                    COUNT(*) AS logins, MIN(event_timestamp) AS first_seen, MAX(event_timestamp) AS last_seen
               FROM SNOWFLAKE.ACCOUNT_USAGE.LOGIN_HISTORY
              WHERE user_name = ''SVC_DBT''
                AND event_timestamp >= DATEADD(day, -30, CURRENT_TIMESTAMP())
              GROUP BY 1, 2, 3, 4
              ORDER BY logins DESC'),
        ARRAY_CONSTRUCT('48 dbt projects in account',            'SHOW DBT PROJECTS IN ACCOUNT')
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
