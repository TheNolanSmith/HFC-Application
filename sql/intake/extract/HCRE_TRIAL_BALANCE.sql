-- HCRE_TRIAL_BALANCE  <-  HCRE cleaning files (General/Cleaning File (HCRE)/*.xlsx), sheet 'TB'.
-- Ported verbatim from hfc_dbt pipelines/01_HCRE_to_parquet.py. HASH_KEY is the snapshot key:
-- changing its inputs resets snp_HCRE_trial_balance history.
CREATE OR REPLACE TABLE HCRE_TRIAL_BALANCE (
    L3                          VARCHAR,
    L4                          VARCHAR,
    PORTCO_ACCOUNT_NUMBER       VARCHAR,
    PORTCO_ACCOUNT_DESCRIPTION  VARCHAR,
    PERIOD_END_DATE             DATE,
    PERPETUAL_YTD               DECIMAL(18,2),
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO HCRE_TRIAL_BALANCE (
    L3, L4, PORTCO_ACCOUNT_NUMBER, PORTCO_ACCOUNT_DESCRIPTION,
    PERIOD_END_DATE, PERPETUAL_YTD,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    L3,
    L4,
    TRIM(PortCo_Account_Number)                           AS PORTCO_ACCOUNT_NUMBER,
    PortCo_Account_Description                      AS PORTCO_ACCOUNT_DESCRIPTION,
    '1899-12-30'::DATE
        + TRY_CAST(Date AS INTEGER)                 AS PERIOD_END_DATE,
    COALESCE(TRY_CAST(Perpetual AS DECIMAL(18,2)), 0)            AS PERPETUAL_YTD,
    $file                                           AS SOURCE,
    $run_id                                         AS RUN_ID,
    $run_ts::TIMESTAMPTZ                            AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
    L3,
    L4,
    TRIM(PortCo_Account_Number),
    CAST('1899-12-30'::DATE
        + TRY_CAST(Date AS INTEGER) AS VARCHAR)
    ))                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='TB', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
