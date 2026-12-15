-- HCRE_ADJUSTMENTS  <-  HCRE cleaning files (General/Cleaning File (HCRE)/*.xlsx), sheet 'Adj. TB'.
-- Ported verbatim from hfc_dbt pipelines/01_HCRE_to_parquet.py.
-- Known issue kept on purpose: the account number is NOT trimmed here (TB and Ref Key trim it).
-- Fixing it resets snp_HCRE_adjustments history, so it is a planned migration, not a side edit.
CREATE OR REPLACE TABLE HCRE_ADJUSTMENTS (
    L3                          VARCHAR,
    L4                          VARCHAR,
    PORTCO_ACCOUNT_NUMBER       VARCHAR,
    PORTCO_ACCOUNT_DESCRIPTION  VARCHAR,
    PERIOD_END_DATE             DATE,
    PERIODIC_ADJUSTMENT         DECIMAL(18,2),
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO HCRE_ADJUSTMENTS (
    L3, L4, PORTCO_ACCOUNT_NUMBER, PORTCO_ACCOUNT_DESCRIPTION,
    PERIOD_END_DATE, PERIODIC_ADJUSTMENT,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    L3,
    L4,
    PortCo_Account_Number                           AS PORTCO_ACCOUNT_NUMBER,
    PortCo_Account_Description                      AS PORTCO_ACCOUNT_DESCRIPTION,
    '1899-12-30'::DATE
        + TRY_CAST(Date AS INTEGER)                 AS PERIOD_END_DATE,
    COALESCE(TRY_CAST(Periodic AS DECIMAL(18,2)), 0)             AS PERIODIC_ADJUSTMENT,
    $file                                           AS SOURCE,
    $run_id                                         AS RUN_ID,
    $run_ts::TIMESTAMPTZ                            AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
    L3,
    L4,
    PortCo_Account_Number,
    CAST('1899-12-30'::DATE
        + TRY_CAST(Date AS INTEGER) AS VARCHAR)
    ))                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='Adj. TB', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
