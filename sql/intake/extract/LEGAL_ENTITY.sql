-- LEGAL_ENTITY  <-  Database Structures to Maintain/Entities Key.xlsx, sheet 'Legal_Entity_Granularity'.
-- Ported verbatim from hfc_dbt pipelines/01_entities_to_parquet.py (loads with COMPANY / INDUSTRY / SECTOR, all or none).
CREATE OR REPLACE TABLE LEGAL_ENTITY (
    COMPOSITE_KEY               VARCHAR,
    L3                          VARCHAR,
    L4                          VARCHAR,
    LEGAL_NAME                  VARCHAR,
    REPORTING_NAME              VARCHAR,
    ABBREVIATED_NAME            VARCHAR,
    ENTITY_ROLE                 VARCHAR,
    LEGAL_STRUCTURE             VARCHAR,
    TAX_FLOWTHROUGH             VARCHAR,
    GEOGRAPHY_PHYSICAL          VARCHAR,
    GEOGRAPHY_LEGAL             VARCHAR,
    DATE_FORMED                 DATE,
    DATE_PURCHASED              DATE,
    EIN                         VARCHAR,        -- VARCHAR intentionally, never numeric
    MANAGER                     VARCHAR,
    REGISTERED_AGENT            VARCHAR,
    REGISTERED_AGENT_ADDRESS    VARCHAR,
    ACQUISITION_ID              INTEGER,
    ACTIVE                      BOOLEAN,
    SOLD                        BOOLEAN,
    REPORTING                   BOOLEAN,
    ORG_CHART_FLAG              VARCHAR,
    HAT_TRICK_CAPTIVE           BOOLEAN,
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO LEGAL_ENTITY (
    COMPOSITE_KEY, L3, L4,
    LEGAL_NAME, REPORTING_NAME, ABBREVIATED_NAME,
    ENTITY_ROLE, LEGAL_STRUCTURE, TAX_FLOWTHROUGH,
    GEOGRAPHY_PHYSICAL, GEOGRAPHY_LEGAL,
    DATE_FORMED, DATE_PURCHASED, EIN, MANAGER,
    REGISTERED_AGENT, REGISTERED_AGENT_ADDRESS,
    ACQUISITION_ID, ACTIVE, SOLD, REPORTING, ORG_CHART_FLAG, HAT_TRICK_CAPTIVE,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    L3_CODE || L4_CODE                              AS COMPOSITE_KEY,
    L3_CODE                                         AS L3,
    L4_CODE                                         AS L4,
    LEGAL_NAME,
    REPORTING_NAME,
    ABBREVIATED_NAME,
    ENTITY_ROLE,
    LEGAL_STRUCTURE,
    TAX_FLOWTHROUGH,
    GEOGRAPHY_PHYSICAL,
    GEOGRAPHY_LEGAL,
    CASE
        WHEN TRY_CAST(DATE_FORMED AS INTEGER) IS NOT NULL
            THEN '1899-12-30'::DATE + TRY_CAST(DATE_FORMED AS INTEGER)
        ELSE NULL
    END                                             AS DATE_FORMED,
    CASE
        WHEN TRY_CAST(DATE_PURCHASED AS INTEGER) IS NOT NULL
            THEN '1899-12-30'::DATE + TRY_CAST(DATE_PURCHASED AS INTEGER)
        ELSE NULL
    END                                             AS DATE_PURCHASED,
    EIN,
    MANAGER,
    REGISTERED_AGENT,
    REGISTERED_AGENT_ADDRESS,
    TRY_CAST(ACQUISITION_ID AS INTEGER)             AS ACQUISITION_ID,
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
    CASE UPPER(TRIM(SOLD))
        WHEN 'TRUE'  THEN TRUE
        WHEN 'YES'   THEN TRUE
        WHEN '1'     THEN TRUE
        WHEN 'Y'     THEN TRUE
        WHEN 'FALSE' THEN FALSE
        WHEN 'NO'    THEN FALSE
        WHEN '0'     THEN FALSE
        WHEN 'N'     THEN FALSE
        ELSE NULL
    END                                             AS SOLD,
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
    ORG_CHART_FLAG,
    CASE UPPER(TRIM(HAT_TRICK_CAPTIVE))
        WHEN 'TRUE'  THEN TRUE
        WHEN 'YES'   THEN TRUE
        WHEN '1'     THEN TRUE
        WHEN 'Y'     THEN TRUE
        WHEN 'FALSE' THEN FALSE
        WHEN 'NO'    THEN FALSE
        WHEN '0'     THEN FALSE
        WHEN 'N'     THEN FALSE
        ELSE NULL
    END                                             AS HAT_TRICK_CAPTIVE,
    $file                                           AS SOURCE,
    $run_id                                         AS RUN_ID,
    $run_ts::TIMESTAMPTZ                            AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
        L3_CODE, L4_CODE
    ))                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='Legal_Entity_Granularity', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
