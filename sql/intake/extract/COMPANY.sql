-- COMPANY  <-  Entities Key.xlsx, sheet 'Company_Granularity'.
-- Ported verbatim from hfc_dbt pipelines/01_entities_to_parquet.py.
CREATE OR REPLACE TABLE COMPANY (
    L3                          VARCHAR,
    REPORTING_NAME              VARCHAR,
    ABBREVIATED_NAME            VARCHAR,
    GEOGRAPHY                   VARCHAR,
    LOCATION_GROUPING           VARCHAR,
    SECTOR_CODE                 VARCHAR,
    INDUSTRY_CODE               VARCHAR,
    REPORTING                   BOOLEAN,
    ACTIVE                      BOOLEAN,
    POWER_BI                    BOOLEAN,
    HQ_ADDRESS                  VARCHAR,
    WEBSITE                     VARCHAR,
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO COMPANY (
    L3,
    REPORTING_NAME, ABBREVIATED_NAME,
    GEOGRAPHY, LOCATION_GROUPING, REPORTING, POWER_BI, ACTIVE, SECTOR_CODE, INDUSTRY_CODE, HQ_ADDRESS, WEBSITE,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    L3_CODE                                         AS L3,
    REPORTING_NAME,
    ABBREVIATED_NAME,
    GEOGRAPHY,
    LOCATION_GROUPING,
    CASE UPPER(TRIM(REPORTING))
        WHEN 'TRUE'  THEN TRUE
        WHEN 'YES'   THEN TRUE
        WHEN '1'     THEN TRUE
        WHEN 'Y'     THEN TRUE
        WHEN 'FALSE' THEN FALSE
        WHEN 'NO'    THEN FALSE
        WHEN '0'     THEN FALSE
        WHEN 'N'     THEN FALSE
        ELSE NULL
    END                                             AS REPORTING,
    CASE UPPER(TRIM(POWER_BI))
        WHEN 'TRUE'  THEN TRUE
        WHEN 'YES'   THEN TRUE
        WHEN '1'     THEN TRUE
        WHEN 'Y'     THEN TRUE
        WHEN 'FALSE' THEN FALSE
        WHEN 'NO'    THEN FALSE
        WHEN '0'     THEN FALSE
        WHEN 'N'     THEN FALSE
        ELSE NULL
    END                                             AS POWER_BI,
    CASE UPPER(TRIM(ACTIVE))
        WHEN 'TRUE'  THEN TRUE
        WHEN 'YES'   THEN TRUE
        WHEN '1'     THEN TRUE
        WHEN 'Y'     THEN TRUE
        WHEN 'FALSE' THEN FALSE
        WHEN 'NO'    THEN FALSE
        WHEN '0'     THEN FALSE
        WHEN 'N'     THEN FALSE
        ELSE NULL
    END                                             AS ACTIVE,
    SECTOR                                          AS SECTOR_CODE,
    INDUSTRY                                        AS INDUSTRY_CODE,
    HQ_ADDRESS,
    WEBSITE,
    $file                                           AS SOURCE,
    $run_id                                         AS RUN_ID,
    $run_ts::TIMESTAMPTZ                            AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
        L3_CODE
    ))                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='Company_Granularity', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
