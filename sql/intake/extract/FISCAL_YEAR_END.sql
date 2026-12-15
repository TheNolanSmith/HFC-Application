-- FISCAL_YEAR_END  <-  Database Structures to Maintain/Fiscal Year End Key.xlsx, sheet 'Year_End'.
-- Ported verbatim from hfc_dbt pipelines/01_fiscal_year_to_parquet.py.
CREATE OR REPLACE TABLE FISCAL_YEAR_END (
    L3                          VARCHAR,
    L4                          VARCHAR,
    FISCAL_YEAR_END_MONTH       INTEGER,
    DATE_FROM                   DATE,
    DATE_TO                     DATE,           -- NULL = currently active record
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO FISCAL_YEAR_END (
    L3, L4, FISCAL_YEAR_END_MONTH, DATE_FROM, DATE_TO,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    L3_CODE                                         AS L3,
    L4_CODE                                         AS L4,
    TRY_CAST(FISCAL_YEAR_END_MONTH AS INTEGER)      AS FISCAL_YEAR_END_MONTH,
    '1899-12-30'::DATE
        + TRY_CAST(DATE_FROM AS INTEGER)            AS DATE_FROM,
    '1899-12-30'::DATE
        + TRY_CAST(DATE_TO AS INTEGER)              AS DATE_TO,
    $file                                           AS SOURCE,
    $run_id                                         AS RUN_ID,
    $run_ts::TIMESTAMPTZ                            AS RUN_TIMESTAMP,
    -- Hash excludes DATE_TO intentionally (a record closing out is a change the snapshot detects)
    MD5(CONCAT_WS('|',
        L3_CODE,
        L4_CODE,
        CAST('1899-12-30'::DATE
            + TRY_CAST(DATE_FROM AS INTEGER) AS VARCHAR)
    ))                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='Year_End', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
