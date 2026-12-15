-- HCRE_PROP_KEY  <-  HCRE Master Ref Key.xlsx, sheet 'Prop Key'.
-- Ported verbatim from hfc_dbt pipelines/01_HCRE_ref_key_to_parquet.py.
CREATE OR REPLACE TABLE HCRE_PROP_KEY (
    L3                          VARCHAR,
    L4                          VARCHAR,
    L4_NAME                     VARCHAR,
    NICKNAME                    VARCHAR,
    SQUARE_FEET                 INTEGER,
    GEOGRAPHY                   VARCHAR,
    GROUP_DETAIL                VARCHAR,
    SOURCE                      VARCHAR,
    RUN_ID                      VARCHAR,
    RUN_TIMESTAMP               TIMESTAMPTZ,
    HASH_KEY                    VARCHAR
);
-- @insert
INSERT INTO HCRE_PROP_KEY (
     L3 , L4, L4_NAME, NICKNAME, SQUARE_FEET,
     GEOGRAPHY, GROUP_DETAIL, SOURCE, RUN_ID, RUN_TIMESTAMP, HASH_KEY
)
SELECT
        L3                          ,
        L4                          ,
        L4_Company                  AS L4_NAME,
        Nickname                    AS NICKNAME,
        TRY_CAST(Sqrft AS INTEGER)  AS SQUARE_FEET,
        Geography                   AS GEOGRAPHY,
        Groupdetail                 AS GROUP_DETAIL,
        $file                       AS SOURCE,
        $run_id                     AS RUN_ID,
        $run_ts::TIMESTAMPTZ        AS RUN_TIMESTAMP,
    MD5(CONCAT_WS('|',
        L3,
        L4)
    )                                              AS HASH_KEY
FROM read_xlsx(
    $file, sheet='Prop Key', header=true,
    normalize_names=true, ignore_errors=false, all_varchar=true
)
