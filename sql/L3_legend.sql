-- L3 LEGEND EXPORT -> the L3 model's Legend sheet, 9 columns A:I (layouts.L3.legend).
-- Same as "L3 Legend" in Model Templates\Queries\Legend queries.sql, filtered by the model's code.
-- Rows: every L4 for the L3 that has ever had TB financials (DATA_THROUGH_DATE not null), active or not.
-- Financial Start / End come out as formula text; Excel makes them live MINIFS/MAXIFS.
-- The row numbers in them assume data starts at row 2 (header row 1), as in the template.
SELECT
    e.SECTOR_CODE                                     AS INDUSTRY_NAME,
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
           ROW_NUMBER() OVER (ORDER BY d.L3, d.L4) + 1 AS rn
    FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS d
    WHERE d.L3 IN %(l3_codes)s
      AND d.DATA_THROUGH_DATE IS NOT NULL      -- has ever had TB financials
) e
ORDER BY e.rn
