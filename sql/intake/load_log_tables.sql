-- Intake load log, in HFC_DATA.INTAKE (owned by SVC_INTAKE_ROLE; DATAENGINEER_ROLE and SYSADMIN can read).
-- Created by the app on its first push (CREATE TABLE IF NOT EXISTS). Append-only: the app only INSERTs.
-- {schema} is replaced with intake.database + intake.log_schema.

CREATE TABLE IF NOT EXISTS {schema}.LOAD_RUN (
    RUN_ID          VARCHAR,
    STARTED_AT      TIMESTAMP_TZ,
    FINISHED_AT     TIMESTAMP_TZ,
    USER_NAME       VARCHAR,
    HOST            VARCHAR,
    TARGET          VARCHAR,          -- e.g. HFC_DATA.LANDING_APP
    SOURCES         VARCHAR,          -- comma list of intake source names
    STATUS          VARCHAR,          -- SUCCESS | PARTIAL | FAILED | EXTRACT_ONLY
    FILES_OK        NUMBER,
    FILES_FAILED    NUMBER,
    TABLES_PUSHED   NUMBER,
    ROWS_PUSHED     NUMBER,
    PARITY          VARCHAR,          -- e.g. '15 match, 2 different'
    SECONDS         NUMBER(10,1),
    MESSAGE         VARCHAR
) COMMENT = 'HFC-Application intake: one row per load run';

CREATE TABLE IF NOT EXISTS {schema}.LOAD_TABLE (
    RUN_ID          VARCHAR,
    TABLE_NAME      VARCHAR,
    SOURCE_NAME     VARCHAR,
    ROWS_EXTRACTED  NUMBER,
    ROWS_LOADED     NUMBER,
    STATUS          VARCHAR,          -- LOADED | NOT_LOADED
    MESSAGE         VARCHAR
) COMMENT = 'HFC-Application intake: one row per table per run';

CREATE TABLE IF NOT EXISTS {schema}.LOAD_ERROR (
    RUN_ID          VARCHAR,
    SOURCE_NAME     VARCHAR,
    FILE_PATH       VARCHAR,
    ERROR_TYPE      VARCHAR,
    ERROR_MESSAGE   VARCHAR,
    LOGGED_AT       TIMESTAMP_TZ DEFAULT CURRENT_TIMESTAMP()
) COMMENT = 'HFC-Application intake: files or sources that did not load (the old pipeline only printed these)';

CREATE TABLE IF NOT EXISTS {schema}.LOAD_PARITY (
    RUN_ID              VARCHAR,
    TABLE_NAME          VARCHAR,
    COMPARED_WITH       VARCHAR,      -- hfc_dbt parquet file, or HFC_DATA.LANDING.<table>
    STATUS              VARCHAR,      -- MATCH | DIFFERENT | NO_OLD_FILE | NO_LANDING_TABLE | ERROR
    APP_ROWS            NUMBER,
    OLD_ROWS            NUMBER,
    ONLY_IN_APP         NUMBER,
    ONLY_IN_OLD         NUMBER,
    L3_DIFFS            VARCHAR,      -- 'BLIN (12/10), ...' = rows only in app / only in old
    OLD_LOADED_AT       TIMESTAMP_TZ,
    NOTE                VARCHAR,
    CHECKED_AT          TIMESTAMP_TZ DEFAULT CURRENT_TIMESTAMP()
) COMMENT = 'HFC-Application intake: app load vs the old hfc_dbt pipeline, per table per run (evidence for cutover)';
