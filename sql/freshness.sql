-- FRESHNESS: one row per L3 saying how current its data is. Drives the Status board
-- and expands L2 "prefix:" rules.
--
-- DATA_HASH fingerprints exactly the rows/columns the L3 export pulls (same 3-year
-- window), so ANY change - new JE, restatement, remap, re-load - flags the model as
-- "Updated data" without needing a loaded-at timestamp in the mart.
--
-- LATEST_PERIOD and the hash skip all-zero rows, exactly like L3_tb.sql, so "Through" is the last month
-- that actually lands in the model (the mart can hold zero-only months past the real close, e.g.
-- BLIN Oct-Nov 2026). START_DATE still uses MAX(DATE) over every row, as L3_tb.sql does.
WITH win AS (
    SELECT
        L3,
        MAX(IFF(ABS(COALESCE(PERIODIC, 0)) < 0.0005
                AND ABS(COALESCE(PERPETUAL_YTD, 0)) < 0.0005, NULL, DATE)) AS LATEST_PERIOD,
        DATE_TRUNC('YEAR', DATEADD(YEAR, -3, MAX(DATE)))    AS START_DATE
    FROM HFC_DATA.MARTS.MART_ACCOUNT_ACTUALS_DETAILS
    GROUP BY L3
)
SELECT
    w.L3                        AS L3_CODE,
    MAX(n.COMPANY_NAME)         AS L3_NAME,
    MAX(n.INDUSTRY_NAME)        AS INDUSTRY_NAME,   -- same field as the Legend's industry column; names L2s by letter
    w.LATEST_PERIOD,
    NULL::TIMESTAMP_NTZ         AS LAST_LOADED_AT,
    HASH_AGG(
        d.DATE, d.L4, d.FINANCIAL_REPORT,
        d.MAPPING_NUMBER_FINANCIAL, d.MAPPING_NAME_FINANCIAL,
        d.MAPPING_NUMBER_HIGH, d.MAPPING_NAME_HIGH,
        d.MAPPING_NUMBER_MID, d.MAPPING_NAME_MID,
        d.MAPPING_NUMBER_LOW, d.MAPPING_NAME_LOW,
        d.PORTCO_ACCOUNT_NUMBER, d.PORTCO_ACCOUNT_DESCRIPTION,
        d.PERIODIC, d.PERPETUAL_YTD, d.ACQUISITION_DETAIL
    )::VARCHAR                  AS DATA_HASH
FROM win w
JOIN HFC_DATA.MARTS.MART_ACCOUNT_ACTUALS_DETAILS d
  ON d.L3 = w.L3
 AND d.DATE >= w.START_DATE
 AND NOT (ABS(COALESCE(d.PERIODIC, 0)) < 0.0005
      AND ABS(COALESCE(d.PERPETUAL_YTD, 0)) < 0.0005)
LEFT JOIN (
    SELECT L3, MAX(COMPANY_NAME) AS COMPANY_NAME,     -- display names only; not in the hash
           MAX(INDUSTRY_NAME) AS INDUSTRY_NAME
    FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS
    GROUP BY L3
) n
  ON n.L3 = w.L3
GROUP BY w.L3, w.LATEST_PERIOD
ORDER BY w.L3
