-- L3 LEGEND EXPORT -> the L3 model's Legend sheet, 9 columns A:I (layouts.L3.legend).
-- Same as "L3 Legend" in Model Templates\Queries\Legend queries.sql, filtered by the model's code.
-- Rows: every L4 on file for the L3 (active, inactive or sold), as in the hand-run query (5 Dec 2026).
-- INDUSTRY_NAME is the industry name, not SECTOR_CODE (aligned 5 Dec 2026).
-- Financial Start / End come out as formula text; Excel makes them live MINIFS/MAXIFS.
-- The row numbers in them assume data starts at row 2 (header row 1), as in the template.
SELECT
    e.INDUSTRY_NAME                                   AS INDUSTRY_NAME,
    e.COMPANY_LOCATION                                AS GEOGRAPHY,
    e.COMPANY_NAME                                    AS L3_COMPANY,
    e.ENTITY_NAME                                     AS L4_COMPANY,
    e.L3,
    e.L4,
    '=MINIFS(TB!$A:$A,TB!$C:$C,F' || e.rn || ')'      AS "Financial Start",
    '=MAXIFS(TB!$A:$A,TB!$C:$C,F' || e.rn || ')'      AS "Financial End",
    e.DATE_PURCHASED                                  AS PURCHASE_DATE
FROM (
    SELECT d.*,
           ROW_NUMBER() OVER (ORDER BY d.L4) + 1 AS rn
    FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS d
    WHERE d.L3 IN %(l3_codes)s
) e
ORDER BY e.rn
