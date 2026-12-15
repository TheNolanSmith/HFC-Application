-- CLOSING_DATA  <-  General/Closing Tracker.xlsx, sheet 'Closing Tracker' (A3:AT1000).
-- Ported verbatim from hfc_dbt pipelines/01_closing_details_to_parquet.py
-- (HASH_KEY = L3 + row number, so inserting a row above shifts later keys).
CREATE OR REPLACE TABLE CLOSING_DATA (
    L3                          VARCHAR,
    ACQUISITION_NUMBER          INTEGER,
    PURCHASE_DATE               DATE,
    ENTITY_TYPE                 VARCHAR,
    PURCHASE_TYPE               VARCHAR,
    ENTERPRISE_VALUE            DECIMAL(18,2),
    TTM_EBITDA_BASIS            DECIMAL(18,2),
    TTM_EBITDA_AT_OFFER         DECIMAL(18,2),
    TTM_EBITDA_AT_CLOSE         DECIMAL(18,2),
    DUE_AT_CLOSE                DECIMAL(18,2),
    DEBT_AT_CLOSE               DECIMAL(18,2),
    CASH_AT_CLOSE               DECIMAL(18,2),
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO CLOSING_DATA (
    L3, ACQUISITION_NUMBER, PURCHASE_DATE, ENTITY_TYPE, PURCHASE_TYPE,
    ENTERPRISE_VALUE, TTM_EBITDA_BASIS, TTM_EBITDA_AT_OFFER, TTM_EBITDA_AT_CLOSE,
    DUE_AT_CLOSE, DEBT_AT_CLOSE, CASH_AT_CLOSE,
    SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
    TRIM(Company_Code)                              AS L3,
    ACQUISITION_CODE                                AS ACQUISITION_NUMBER,
    '1899-12-30'::DATE
            + TRY_CAST(Purchase_Date AS INTEGER)    AS PURCHASE_DATE,
    BusinessReal_Estate                             AS ENTITY_TYPE,
    APASPA                                          AS PURCHASE_TYPE,
    TRY_CAST(Enterprise_value_PP AS DECIMAL(18,2))  AS ENTERPRISE_VALUE,
    TRY_CAST(Expected_Basis AS DECIMAL(18,2))       AS TTM_EBITDA_BASIS,
    TRY_CAST(Ttm_Ebitda_Offer AS DECIMAL(18,2))     AS TTM_EBITDA_AT_OFFER,
    TRY_CAST(Ttm_Ebitda_Close AS DECIMAL(18,2))     AS TTM_EBITDA_AT_CLOSE,
    TRY_CAST(Due_at_Close AS DECIMAL(18,2))         AS DUE_AT_CLOSE,
    TRY_CAST(Debt_at_Close AS DECIMAL(18,2))        AS DEBT_AT_CLOSE,
    TRY_CAST(Cash_Contributed AS DECIMAL(18,2))     AS CASH_AT_CLOSE,
    $file                                           AS SOURCE,
    $run_id                                         AS RUN_ID,
    $run_ts::TIMESTAMPTZ                            AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
        L3,
        ROW_NUMBER() OVER()
    ))                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='Closing Tracker', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true, range='A3:AT1000'
)
