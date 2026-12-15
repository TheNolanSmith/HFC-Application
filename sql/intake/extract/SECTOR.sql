-- SECTOR  <-  Entities Key.xlsx, sheet 'Sector_Granularity'.
-- Ported verbatim from hfc_dbt pipelines/01_entities_to_parquet.py.
CREATE OR REPLACE TABLE SECTOR (
    SECTOR_CODE               VARCHAR,
    REPORTING_NAME              VARCHAR,
    ACTIVE                      BOOLEAN,
    SORT_ORDER                  INTEGER,
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO SECTOR (
    SECTOR_CODE, REPORTING_NAME, ACTIVE, SORT_ORDER,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    SECTOR_CODE,
    REPORTING_NAME,
    CASE UPPER(TRIM(ACTIVE))
        WHEN 'TRUE'  THEN TRUE
        WHEN 'YES'   THEN TRUE
        WHEN '1'     THEN TRUE
        WHEN 'FALSE' THEN FALSE
        WHEN 'NO'    THEN FALSE
        WHEN '0'     THEN FALSE
        ELSE NULL
    END                                             AS ACTIVE,
    TRY_CAST(SORT_ORDER AS INTEGER)                 AS SORT_ORDER,
    $file                                           AS SOURCE,
    $run_id                                         AS RUN_ID,
    $run_ts::TIMESTAMPTZ                            AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
        SECTOR_CODE
    ))                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='Sector_Granularity', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
