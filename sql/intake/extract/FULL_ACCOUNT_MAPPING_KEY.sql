-- FULL_ACCOUNT_MAPPING_KEY  <-  General/HFC Account Mapping Key.xlsx, sheet 'HFC Mapping Key' (C2:L1000).
-- Ported verbatim from hfc_dbt pipelines/01_new_account_mapping.py.
CREATE OR REPLACE TABLE FULL_ACCOUNT_MAPPING_KEY (
    Financial_Report                VARCHAR,
    Financial_Mapping_Number        INTEGER,
    Financial_Mapping_Name          VARCHAR,
    High_Level_Mapping_Number       INTEGER,
    High_Level_Mapping_Name         VARCHAR,
    Mid_Level_Mapping_Number        INTEGER,
    Mid_Level_Mapping_Name          VARCHAR,
    Low_Level_Mapping_Number        INTEGER,
    Low_Level_Mapping_Name          VARCHAR,
    Description                     VARCHAR,
    SOURCE                          VARCHAR,
    RUN_ID                          VARCHAR,
    RUN_TIMESTAMP                   TIMESTAMPTZ,
    HASH_KEY                        VARCHAR
);
-- @insert
INSERT INTO FULL_ACCOUNT_MAPPING_KEY (
    Financial_Report, Financial_Mapping_Number, Financial_Mapping_Name,
    High_Level_Mapping_Number, High_Level_Mapping_Name,
    Mid_Level_Mapping_Number, Mid_Level_Mapping_Name,
    Low_Level_Mapping_Number, Low_Level_Mapping_Name, Description,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    financial_report,
    financial_mapping,
    financial_mapping_name,
    TRY_CAST(high_level_mapping AS INTEGER) AS HIGH_LEVL_MAPPING_NUMBER,
    high_level_mapping_name	,
    TRY_CAST(mid_level_mapping AS INTEGER) AS MID_LEVEL_MAPPING_NUMBER,
    mid_level_mapping_name,
    TRY_CAST(low_level_mapping AS INTEGER) AS LOW_LEVEL_MAPPING_NUMBER,
    low_level_mapping_name,
    description,
    $file                                       AS SOURCE,
    $run_id                                     AS RUN_ID,
    $run_ts::TIMESTAMPTZ                        AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
        Low_Level_Mapping_Number
    ))
FROM read_xlsx(
    $file, sheet='HFC Mapping Key', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true, range='C2:L1000'
)
WHERE
    Low_Level_Mapping_Number IS NOT NULL
