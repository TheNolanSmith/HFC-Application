-- OWNERSHIP_STRUCTURE  <-  Database Structures to Maintain/Ownership Structure.xlsx, sheet 'Ownership'.
-- Ported verbatim from hfc_dbt pipelines/01_ownership_structure.py.
CREATE OR REPLACE TABLE OWNERSHIP_STRUCTURE (
    OWNERSHIP_KEY                   VARCHAR,
    PARENT_ENTITY_KEY               VARCHAR,
    CHILD_ENTITY_KEY                VARCHAR,
    OWNERSHIP_PERCENTAGE            DECIMAL(18,6),
    VALID_FROM_DATE                 DATE,
    VALID_TO_DATE                   DATE,
    CHANGE_EVENT_TYPE               VARCHAR,
    SOURCE                          VARCHAR,
    RUN_ID                          VARCHAR,
    RUN_TIMESTAMP                   TIMESTAMPTZ,
    HASH_KEY                        VARCHAR
);
-- @insert
INSERT INTO OWNERSHIP_STRUCTURE (
    OWNERSHIP_KEY, PARENT_ENTITY_KEY, CHILD_ENTITY_KEY, OWNERSHIP_PERCENTAGE,
    VALID_FROM_DATE, VALID_TO_DATE, CHANGE_EVENT_TYPE,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    TRIM(PARENT_ENTITY_KEY) || ' | ' || TRIM(CHILD_ENTITY_KEY) || ' | ' ||  VALID_FROM_DATE AS    OWNERSHIP_KEY,
    TRIM(PARENT_ENTITY_KEY) AS       PARENT_ENTITY_KEY         ,
    TRIM(CHILD_ENTITY_KEY) AS        CHILD_ENTITY_KEY         ,
    COALESCE(TRY_CAST(OWNERSHIP_PERCENTAGE AS DECIMAL(18,6)), 0) AS OWNERSHIP_PERCENTAGE,
    '1899-12-30'::DATE
        + TRY_CAST(VALID_FROM_DATE AS INTEGER) AS VALID_FROM_DATE,
    '1899-12-30'::DATE
        + TRY_CAST(VALID_TO_DATE AS INTEGER) AS VALID_TO_DATE,
    TRIM(CHANGE_EVENT_TYPE) AS        CHANGE_EVENT_TYPE        ,
    $file                                       AS SOURCE,
    $run_id                                     AS RUN_ID,
    $run_ts::TIMESTAMPTZ                        AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
        OWNERSHIP_KEY
    ))
FROM read_xlsx(
    $file, sheet='Ownership', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
