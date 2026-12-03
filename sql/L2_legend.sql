-- L2 LEGEND EXPORT -> the L2 model's Legend sheet, 11 columns A:K (layouts.L2.legend).
-- Same as the L2 Legend queries in Model Templates\Queries\Legend queries.sql; one query covers
-- prefix groups (prefix:T) and lists (MFMF, MFHE) because the app resolves them to %(l3_codes)s.
-- Financial Start / End match on L3 and L4 (L4 codes repeat across companies); rows assume data at row 2.
-- Purchase Basis shows on the first L4 of each acquisition only, so SUM doesn't double count.
WITH ent AS (
    SELECT *
    FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS
    WHERE L3 IN %(l3_codes)s
      AND DATA_THROUGH_DATE IS NOT NULL        -- has ever had TB financials
),
numbered AS (
    SELECT ent.*,
           ROW_NUMBER() OVER (ORDER BY COMPANY_NAME, L3, L4) + 1                  AS rn,
           ROW_NUMBER() OVER (PARTITION BY KEY_L3_ACQUISITION ORDER BY L4)        AS acq_rank
    FROM ent
)
SELECT
    n.SECTOR_CODE                                     AS INDUSTRY_NAME,
    n.COMPANY_LOCATION                                AS GEOGRAPHY,
    n.COMPANY_NAME                                    AS L3_COMPANY,
    n.ENTITY_NAME                                     AS L4_COMPANY,
    n.L3,
    n.L4,
    '=MINIFS(TB!$A:$A,TB!$B:$B,E' || n.rn || ',TB!$C:$C,F' || n.rn || ')'  AS "Financial Start",
    '=MAXIFS(TB!$A:$A,TB!$B:$B,E' || n.rn || ',TB!$C:$C,F' || n.rn || ')'  AS "Financial End",
    n.DATE_PURCHASED                                  AS PURCHASE_DATE,
    IFF(n.acq_rank = 1, c.TTM_EBITDA_BASIS, NULL)     AS "Purchase Basis",
    NULL                                              AS "EBITDA Forecast"   -- future addition
FROM numbered n
LEFT JOIN HFC_DATA.MARTS.MART_CLOSING_PURCHASE_INFO c
       ON c.KEY_L3_ACQUISITION = n.KEY_L3_ACQUISITION
ORDER BY n.rn
