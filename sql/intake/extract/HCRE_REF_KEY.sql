-- HCRE_REF_KEY  <-  HCRE Master Ref Key.xlsx, sheet 'Ref Key'.
-- Ported verbatim from hfc_dbt pipelines/01_HCRE_ref_key_to_parquet.py (L4 is written NULL; the hash still uses the sheet's L4).
CREATE OR REPLACE TABLE HCRE_REF_KEY (
    L3                          VARCHAR,
    L4                          VARCHAR,
    PORTCO_ACCOUNT_NUMBER       VARCHAR,
    PORTCO_ACCOUNT_DESCRIPTION  VARCHAR,
    MID_LEVEL_MAPPING_NUMBER    INTEGER,
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO HCRE_REF_KEY (
    L3, L4, PORTCO_ACCOUNT_NUMBER, PORTCO_ACCOUNT_DESCRIPTION,
    MID_LEVEL_MAPPING_NUMBER, SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    L3,
    NULL                                            AS L4,
    TRIM(PortCo_Account_Number)                     AS PORTCO_ACCOUNT_NUMBER,
    PortCo_Account_Description                      AS PORTCO_ACCOUNT_DESCRIPTION,
    TRY_CAST(HFOC_ML AS INTEGER)                    AS MID_LEVEL_MAPPING_NUMBER,
    $file                                           AS SOURCE,
    $run_id                                         AS RUN_ID,
    $run_ts::TIMESTAMPTZ                            AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
        L3,
        L4,
        TRIM(PortCo_Account_Number))
    )                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='Ref Key', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
