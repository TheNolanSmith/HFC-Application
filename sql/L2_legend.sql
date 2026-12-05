-- L2 LEGEND EXPORT -> the L2 model's Legend sheet, 11 columns A:K (layouts.L2.legend).
-- Same as the L2 Legend queries in Model Templates\Queries\Legend queries.sql; one query covers
-- prefix groups (prefix:T) and lists (MFMF, MFHE) because the app resolves them to %(l3_codes)s.
-- Rows: every L4 on file for the group's L3s (active, inactive or sold) (aligned 5 Dec 2026).
-- INDUSTRY_NAME is the industry name, not SECTOR_CODE (aligned 5 Dec 2026).
-- Financial Start / End match on L3 and L4 (L4 codes repeat across companies); rows assume data at row 2.
-- Purchase Basis shows on the first L4 of each acquisition only, so SUM doesn't double count.
-- rn is numbered AFTER the join to closing info, so the MINIFS/MAXIFS row references always match
-- the row they sit on, even if the closing mart ever returns two rows for one acquisition.
WITH ent AS (
    SELECT *
    FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS
    WHERE L3 IN %(l3_codes)s
),
ranked AS (
    SELECT ent.*,
           ROW_NUMBER() OVER (PARTITION BY KEY_L3_ACQUISITION ORDER BY L4)        AS acq_rank
    FROM ent
),
joined AS (
    SELECT r.*,
           IFF(r.acq_rank = 1, c.TTM_EBITDA_BASIS, NULL)                          AS PURCHASE_BASIS
    FROM ranked r
    LEFT JOIN HFC_DATA.MARTS.MART_CLOSING_PURCHASE_INFO c
           ON c.KEY_L3_ACQUISITION = r.KEY_L3_ACQUISITION
),
numbered AS (
    SELECT j.*,
           ROW_NUMBER() OVER (ORDER BY COMPANY_NAME, L3, L4) + 1                  AS rn
    FROM joined j
)
SELECT
    n.INDUSTRY_NAME                                   AS INDUSTRY_NAME,
    n.COMPANY_LOCATION                                AS GEOGRAPHY,
    n.COMPANY_NAME                                    AS L3_COMPANY,
    n.ENTITY_NAME                                     AS L4_COMPANY,
    n.L3,
    n.L4,
    '=MINIFS(TB!$A:$A,TB!$B:$B,E' || n.rn || ',TB!$C:$C,F' || n.rn || ')'  AS "Financial Start",
    '=MAXIFS(TB!$A:$A,TB!$B:$B,E' || n.rn || ',TB!$C:$C,F' || n.rn || ')'  AS "Financial End",
    n.DATE_PURCHASED                                  AS PURCHASE_DATE,
    n.PURCHASE_BASIS                                  AS "Purchase Basis",
    NULL                                              AS "EBITDA Forecast"   -- future addition
FROM numbered n
ORDER BY n.rn
