# HFC Model Refresh (HFC-Application)

Nov 19, 2026 · updated Dec 5, 2026 · @Nolan Smith

**Module 2 of HFC-Application.** Module 1, the Financial Intake Router,
takes monthly financials from the inbox through the L4 models and the
reporting tracker; this module is the last step, bringing the L3 and L2
models current. End-to-end flow and combined roadmap:
`HFC-Application Overview.md`.

## Where we left off (5 Dec 2026)

- **5 Dec — Legend SQL aligned with Nolan's hand-run queries:**
  `sql/L3_legend.sql` and `sql/L2_legend.sql` now pull `INDUSTRY_NAME`
  (the industry name; they had been pulling `SECTOR_CODE`, a single
  letter), include every L4 on file (the `DATA_THROUGH_DATE IS NOT NULL`
  filter is gone), and L3 sorts by L4. L2 numbers its rows after the
  closing-info join so Start/End formulas always point at their own row.
  The acquisition nuance is noted in `L2_legend.sql` (see Legend
  queries below). TB SQL already matched. Commit pending on Nolan's PC;
  first test is the IVIK refresh by code.
- **5 Dec — later phase 6 added** to the Overview (headless worker +
  Streamlit-in-Snowflake UI). Still proofing on local Streamlit.

### 3 Dec 2026

- **Working end to end on BLIN (Linstol):** created
  `BLIN_TB (Adjusted TB).xlsx` from the NEW L3 template by code (old
  `BLIN_TBv6.0` files untouched), then reran as an update. TB 29,571 rows
  through Sep 2026; Legend 9 L4s with live Financial Start/End formulas
  and short dates on every row.
- **Last commit:** `132e26d` on main (pushed).
- **Run log** writes to this PC only: `SVC_DBT_ROLE` has no USAGE on
  `HFC_DATA.ADMIN`.
- **BLIN Oct–Nov 2026 not loaded yet** in the L4; the mart holds
  zero-plug rows for those months (see freshness below).
- **Next session:** first L2 refresh; a second L3 by code (IVIK);
  decide the run-log home; then a batch.

## Overview

HFC Model Refresh is the part of the local desktop app (Streamlit,
launched from a desktop icon) that checks Snowflake for new trial
balance data and writes it straight into the L3 and L2 Excel models.
The aim is fewer touch points: no manual export, copy or paste.

## How it fits the intake flow

- **Trigger today:** Nolan opens the Status board and refreshes what is
  flagged New period / Updated data.
- **Trigger later (phase 5):** the reporting tracker and `INTAKE_JOB`
  say when every expected L4 under an L3 is in and run; the Status board
  shows *Waiting on L4s (n of m)* or *Ready*, and ready L3s (then their
  L2s) refresh automatically where `auto_refresh` is on. The data-hash
  check stays the final gate, so a model never refreshes before its data
  is in the mart.
- **Headless:** `app/core/refresh.py` stays free of Streamlit imports so
  the intake scheduler (`intake/jobs.py`) can call it.
- **Registry:** `config/models.csv` seeds the shared Snowflake
  `INTAKE.COMPANY_REGISTRY` (L4 → L3 → L2, model paths, `auto_refresh`)
  and then becomes a local cache.
- **Run log:** proposed to move to `INTAKE.REFRESH_JOB` (written by
  `SVC_INTAKE`), which also settles the open question of whether
  `SVC_DBT_ROLE` can create `HFC_DATA.ADMIN.MODEL_REFRESH_LOG`.

Status: v0.1 built and pushed on 19 Nov 2026. It connects to Snowflake
as SVC_DBT through the dbt profile, and the L3 and L2 TB export SQL is
wired in. First live write: BLIN on 3 Dec 2026 (new model created from
the template, then updated; TB through Sep 2026, Legend loaded).

What it does:

- **Status board:** every registered model, flagged when Snowflake has a
  newer month or changed data since its last refresh.

- **Refresh:** pulls the TB export and writes it into the workbook
  through real Excel, so pivots, charts and links survive. Single model,
  hand-picked set, or an L2 group (its L3s first, then the L2).

- **Run log:** who refreshed what, when, through which month and how
  many rows.

- **Safety:** backup before every write, no save on failure, refuses an
  empty TB export, skips files open in Excel.

## Refresh any L3 by code (3 Dec 2026)

Pick a company code; no registry row needed. Works the same from the
Refresh page (**Any L3 (by code)**) and from PowerShell:

```
.venv\Scripts\python scripts\refresh_model.py BLIN --plan   # show what will happen
.venv\Scripts\python scripts\refresh_model.py BLIN          # run it
```

- **Old style vs new:** a name with a version (`_TBv6.0`, `_TBv1.0 ... - Tim`)
  is an old-style model and is never written. The new template has no
  version: `<CODE>_TB (Adjusted TB).xlsx` (`.xlsm` also accepted).
- **First run** (only old-style files present): copies
  `XXXX_TB (Adjusted TB) NEW L3.xlsx` to `.Models\<CODE>_TB (Adjusted TB).xlsx`,
  clears the Legend sample rows, loads the TB, and adds `L3_<CODE>` to
  `config/models.csv` so the Status board tracks it.
- **Later runs:** back up and update the new model. If it goes missing,
  the next run recreates it from the template.
- **Guards:** a registry row pointing at an old-style file fails with a
  clear message; a failed first run deletes the half-built copy.
- **Legend:** loaded on every run from `sql/L3_legend.sql` (see below).
- **Template paths:** settings now point at the renamed `NEW L3` / `NEW L2`
  files, and if a configured template is renamed again, the app finds
  the `* NEW L3` / `* NEW L2` file in the same folder.

## Where things live

| What                                           | Where                                                                                                                                   |
|------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| GitHub repo                                    | [TheNolanSmith/HFC-Application](https://github.com/TheNolanSmith/HFC-Application), branch main                                          |
| Local clone                                    | C:\Users\nsmith\Documents\HFC-Application                                                                                               |
| Desktop shortcut                               | OneDrive - DHR Global\Desktop\HFC Model Refresh.lnk (runs .venv pythonw + launcher.py)                                                  |
| App URL                                        | http://localhost:8517 (local only)                                                                                                      |
| Settings (git-ignored)                         | config\settings.yaml                                                                                                                    |
| Model registry                                 | config\models.csv                                                                                                                       |
| Export SQL                                     | sql\\ folder                                                                                                                            |
| Local log, demo files, app.log, schema catalog | data\\ (git-ignored)                                                                                                                    |
| Backups before each write                      | ~\HFC-Application\backups, last 5 per model                                                                                             |
| L3 models root                                 | C:\Users\nsmith\DHR Global\Global CF - Documents\Company Financials                                                                     |
| L3 template                                    | ...\General\Cleaning Files\Model Templates\XXXX_TB (Adjusted TB) NEW L3.xlsx (was NEWNEW; renamed 20 Nov 2026)                          |
| L2 template                                    | ...\Model Templates\HFC_Model - (insert group name) NEW L2.xlsx                                                                         |
| Template reference notes                       | ...\Model Templates\Model Templates.md                                                                                                  |
| Hand-run Legend queries (fallback)             | ...\Model Templates\Queries\Legend queries.sql (same SQL the app now runs from sql\L3_legend.sql / L2_legend.sql)                      |
| Snowflake source                               | HFC_DATA.MARTS.MART_ACCOUNT_ACTUALS_DETAILS                                                                                             |
| Snowflake login                                | dbt profile hfc_dbt (~.dbt\profiles.yml): account rlfbgfu-ht68445, user SVC_DBT, role SVC_DBT_ROLE, warehouse HFC_WH_DBT, key-pair auth |

## Architecture

Refresh flow: Snowflake (freshness.sql reads MART_ACCOUNT_ACTUALS_DETAILS for latest period + data hash; L3_tb.sql / L2_tb.sql pull TB rows) -> App on Nolan's PC (Status board compares with the last refresh; refresh.py runs L3s first, then L2s; Run log to SQLite + Snowflake table) -> SharePoint .Models (backup or copy NEW L3 template; Excel via xlwings writes TB, refreshes, saves; new-template model CODE_TB (Adjusted TB)).

refresh flow · Snowflake → app → SharePoint model

The Status board compares each L3's latest period and data hash with its
last successful refresh. A refresh then pulls the TB export, backs up
the model (or copies the template), and writes it through hidden Excel.

| File                     | Role                                                                                            |
|--------------------------|-------------------------------------------------------------------------------------------------|
| launcher.py              | Desktop-icon entry; starts Streamlit on port 8517 if not running, opens the browser             |
| install.ps1              | Creates .venv, installs requirements, copies settings and registry, makes the desktop shortcut  |
| app/Home.py              | Streamlit entry; st.navigation over app/views                                                   |
| app/core/config.py       | Settings (example YAML merged under settings.yaml), SheetLayout                                 |
| app/core/sources.py      | SnowflakeSource (dbt profile auth, freshness, export, catalog) and DemoSource                   |
| app/core/registry.py     | config/models.csv; prefix: and list rules for L2 codes                                          |
| app/core/discovery.py    | Finds company folders and new-template targets; creates models from template                    |
| app/core/refresh.py      | Orchestration: backup or template copy, export, write, log; L3s before L2s, one Excel per batch |
| app/core/excel_writer.py | XlwingsWriter (real runs, COM init per thread) and OpenpyxlWriter (demo/tests)                  |
| app/core/refresh_log.py  | Local SQLite log always; Snowflake log when configured; never breaks a refresh                  |
| app/core/status.py       | Status rules and the board                                                                      |
| app/views/\*.py          | Status board, Refresh, Run log, Models, Settings pages                                          |
| scripts/refresh_model.py | PowerShell runner: refresh L3s by code (create-or-update), --plan for a dry run                 |
| tests/test_core.py       | 20 tests, run with python -m pytest tests                                                       |

## Snowflake connection and SQL

The app signs in with authenticator dbt_profile: at connect time it
reads account, user, key file and passphrase from the hfc_dbt profile,
so no secret is stored in the app. Role, warehouse, database and schema
in settings override the profile when filled. Test connection returns
"Connected as SVC_DBT · role SVC_DBT_ROLE · warehouse HFC_WH_DBT".

| File                         | Returns                                                                    | Notes                                                                                                                                      |
|------------------------------|----------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------|
| freshness.sql                | One row per L3: L3_CODE, L3_NAME, LATEST_PERIOD, LAST_LOADED_AT, DATA_HASH | DATA_HASH = HASH_AGG of the exported columns over the same 3-year window, so any change flags the model. The mart has no loaded-at column. LATEST_PERIOD and the hash skip all-zero rows like L3_tb.sql (3 Dec): an upstream process plugs zero rows for unreported months, so without this "Through" ran ahead of the model (BLIN showed Nov, TB ended Sep). L3_NAME = COMPANY_NAME from MART_ENTITY_COMPANY_DETAILS. |
| L3_tb.sql                    | 17 columns, DATE to ACQUISITION_DETAIL                                     | Nolan's L3 export; WHERE L3 IN %(l3_codes)s; YTD + 3 prior years; zero rows dropped; amounts × -1                                          |
| L2_tb.sql                    | 15 columns, no portco account columns, amounts summed                      | Nolan's L2 export; one query covers prefix and list groups                                                                                 |
| L3_legend.sql, L2_legend.sql | L3: 9 columns A:I; L2: 11 columns A:K                                      | On since 3 Dec 2026: the manual Legend queries, filtered WHERE L3 IN %(l3_codes)s. Financial Start/End arrive as formula text (rows from 2). An empty result leaves the sheet as it is. Aligned with the hand-run queries 5 Dec (INDUSTRY_NAME, all L4s on file). |
| refresh_log_table.sql        | Team log table HFC_DATA.ADMIN.MODEL_REFRESH_LOG                            | Created on first log write if the role allows                                                                                              |

The app renders %(l3_codes)s as a quoted IN list itself, with codes
limited to letters, digits, \_ and -. It does not use driver binding,
because snowflake-connector 3.x and 5.x expand lists differently. A
\<\<placeholder\>\> left in any SQL file stops that step with a clear
message. Neither the cloud workspace nor the computer's sandbox can
reach Snowflake; only the app on Nolan's PC can.

### Legend queries (20 Nov 2026; in the app since 3 Dec 2026; aligned 5 Dec 2026)

The app now runs these on every refresh (sql/L3_legend.sql,
sql/L2_legend.sql). The hand-run copies in Queries\Legend queries.sql
stay as a fallback (paste at Legend!A2). Source is
MART_ENTITY_COMPANY_DETAILS (no separate Legend mart needed for now),
every L4 on file for the code(s) including inactive/sold ones.
INDUSTRY_NAME = INDUSTRY_NAME (the name, not SECTOR_CODE; fixed 5 Dec);
GEOGRAPHY = COMPANY_LOCATION; PURCHASE_DATE = DATE_PURCHASED; L2
Purchase Basis = MART_CLOSING_PURCHASE_INFO.TTM_EBITDA_BASIS on the
first L4 of each acquisition only (provisional); EBITDA Forecast blank.
Financial Start/End come out as MINIFS/MAXIFS formula text (L2 also
matches on L3 because L4 codes repeat across companies). Full column
mapping is in Model Templates.md, section Legend export queries.

**Acquisitions and Purchase Basis (5 Dec 2026).** The source is the
app's `sql/` files; the hand-run copies in `Queries\Legend queries.sql`
should match them (the L2 row-numbering change isn't in the hand-run
copy yet).

- `MART_CLOSING_PURCHASE_INFO` has one row per L3 + acquisition number
  (IVIK 1, IVIK 2, ...; numbering starts at 1 and counts up with each
  later acquisition of that L3). `KEY_L3_ACQUISITION` carries that pair
  and is also on `MART_ENTITY_COMPANY_DETAILS` per L4, which is how L4s
  tie to their acquisition. It comes from the core closing and entity
  tables (L3 + acquisition ID).
- How it works today: each L4 joins (LEFT JOIN) to the acquisition its
  own key points to. The basis shows once per L3 + acquisition, on the
  first L4 of that acquisition (lowest L4 code); every other L4 in it is
  blank, so SUM counts each deal once. L4s with no acquisition key get
  a blank.
- Rows are numbered after the join, so the MINIFS/MAXIFS references
  stay right even if the closing mart ever returns two rows for one key.
- **Deferred on purpose:** a full multi-acquisition view (total basis
  per L3 across acquisitions, or acquisition 1 only). Not a concern
  today; revisit when it's needed.

## Model discovery, templates and workbook layout

The app always writes to the new-template file, \<CODE\>\_TB (Adjusted
TB).xlsx in the company's .Models folder. If that file doesn't exist
yet, the refresh copies the NEW L3 template there first.

- **Path convention:** Company Financials\<CODE\>\_\<Company
  name\>.Models\<CODE\>\_TB (Adjusted TB).xlsx. Old-template files such
  as IVIK_TBv6.0 (Adjusted TB).xlsm are ignored.

- **Company folder match:** the folder name starts with the code
  followed by \_, space or -. 116 folders exist; only IVIK and RKFL had
  a new-version model on 19 Nov 2026.

- **Sync on the Models page:** Scan Snowflake + SharePoint lists every
  L3 code in Snowflake with its folder, target file and old versions.
  Add puts them in the registry; codes with no data in the last 6 months
  go in switched off.

- **New model from template:** the copy's Legend sample rows (Texas
  Bragg) are cleared, typed values only, so the Financial Start/End
  formulas stay. If the refresh fails, the half-built copy is deleted.

- **L2 models:** the registry takes l3_codes as prefix:T (a vertical) or
  a list (MFMF, MFHE, ...). Location and naming are not decided yet.

| Sheet         | Layout                                                                                                                                                           |
|---------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| L3 TB         | Headers row 1, data A:Q (17 columns) from row 2, no formula columns                                                                                              |
| L2 TB         | Headers row 1, data A:O (15 columns) from row 2                                                                                                                  |
| L3 Legend     | 9 columns A:I: INDUSTRY_NAME, GEOGRAPHY, L3_COMPANY, L4_COMPANY, L3, L4, Financial Start (G, formula), Financial End (H, formula), PURCHASE_DATE                  |
| L2 Legend     | 11 columns A:K: the L3's nine plus Purchase Basis (J) and EBITDA Forecast (K), added 20 Nov 2026                                                                 |
| Report sheets | Read only the pivots (one cache on the TB, refresh on open); RefreshAll after the write updates everything                                                       |

Writes go through xlwings (a hidden, private Excel). The order: manual
calculation, clear the old data block across the full header width,
write in 50k-row chunks, copy each column's number format from the
first data row down (templates only format their sample rows, e.g.
Legend dates on rows 2-9), optional Excel Table resize, RefreshAll,
recalculate, save. openpyxl is used only for demo mode and tests,
because saving real models with it damages pivots, charts and external
links.

## App pages and statuses

| Page           | What it does                                                                                                                                                                                     |
|----------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Status board   | Metrics (need refresh, current, problems, latest period); one row per model; models needing a refresh are pre-ticked; refresh in one click. Snowflake result cached 5 min; Check now re-queries. |
| Refresh models | Any L3 (by code): pick codes, see Create/Update per code, run (registers the model on success). Or an L2 group (its registered L3s + the L2), or hand-pick; live log and results table |
| Run log        | Filter by model, status, user; CSV download. Reads the Snowflake log if reachable, else the local SQLite log.                                                                                    |
| Models         | Edit the registry in place; Sync L3 models from Snowflake + SharePoint; scan a folder for workbooks                                                                                              |
| Settings       | Demo toggle, Snowflake sign-in (dbt profile default), paths and templates, layouts YAML, Test connection, Export schema catalog, SQL file readiness                                              |

| Status          | Meaning                                                                            |
|-----------------|------------------------------------------------------------------------------------|
| Missing file    | No workbook at the path and no template to create one                              |
| New model       | No new-template workbook yet; the refresh creates it from the template             |
| No data         | None of the model's L3 codes are in the freshness query                            |
| Never refreshed | No successful run in the log                                                       |
| New period      | Snowflake has a later month than the model was refreshed through                   |
| Updated data    | Same month, but the data fingerprint changed (restatement, late JE, remap, reload) |
| Current         | Nothing new since the last refresh                                                 |

The sidebar shows DEMO MODE or SNOWFLAKE, the version, and Quit app,
which stops the background server. After a code change, Quit and reopen
from the icon; the server keeps old code loaded until restarted.

## Decisions and working rules

Decisions made:

- Local Streamlit app on Nolan's PC (not Streamlit in Snowflake),
  because it must open and write SharePoint-synced Excel files.

- v1 scope: status board, push TB exports into models, batch refresh,
  refresh log.

- Reuse the SVC_DBT key pair through the dbt profile rather than
  personal SSO.

- Always load into the new-template L3; create it from the NEW L3
  template when missing. Never write to old v-numbered files.

- Detect changes with a data hash, because the mart has no loaded-at
  timestamp.

- Keep the calendar-start 3-year window (YTD + 3 prior years = 48
  months), as in Model Templates.md.

- Legend: loaded by the app from MART_ENTITY_COMPANY_DETAILS (3 Dec);
  all L4s per L3 so past entities show; Financial Start/End stay live
  formulas.

- Legend SQL follows Nolan's hand-run queries (5 Dec): INDUSTRY_NAME
  (not SECTOR_CODE), every L4 on file, no DATA_THROUGH_DATE filter.

- Purchase Basis: one value per L3 + acquisition, on its first L4; full
  multi-acquisition handling deferred (5 Dec).

Working rules for Claude on this repo:

- Never run git through the device bridge, not even git status: it
  leaves .git\index.lock behind. Write files, then give Nolan the
  PowerShell commands.

- Deletes are blocked on the bridge; to switch a SQL step off, leave its
  file comment-only.

- Read CLAUDE.md in the repo and Model Templates.md in the templates
  folder before changing anything.

- Never save real models with openpyxl; never change workbook headers or
  formats, only the data block.

- No heavy formulas on the TB; large TBs (200k+ rows) freeze Excel.

- On Windows, pytest isn't on PATH: use .venv\Scripts\python -m pytest
  tests (20 tests passing). LF to CRLF warnings on commit are normal.

- Restart the app after code changes (Quit app, then the desktop icon).

## Open items and next steps

- [x] Commit and push (3e5b93c, 132e26d on 3 Dec)

- [x] Test one New model company created from the template: BLIN

- [ ] Refresh IVIK by code as a second company; check TB, Spread and
  pivots

- [ ] Sync L3 models on the Models page, then try a small batch

- [x] BLIN created from the template by code and TB loaded (3 Dec,
  29,571 rows; data through Sep 2026)

- [x] BLIN rerun as an update: Legend 9 rows, G:H live formulas,
  short dates on all rows (number-format carry-down fixed row 10)

- [ ] Update BLIN's L4 for Oct and Nov 2026, then refresh BLIN; it
  should show New period

- [ ] First L2 refresh (e.g. prefix:T) once its location and naming are
  decided

- [ ] Confirm Purchase Basis field (TTM_EBITDA_BASIS for now) and find a
  source for EBITDA Forecast

- [x] Legend SQL aligned with the hand-run queries: INDUSTRY_NAME, all
  L4s on file, L2 rows numbered after the closing join (5 Dec)

- [ ] Commit the 5 Dec SQL + doc changes; Quit and reopen the app

- [ ] Run the two Legend checks in Snowflake: no duplicate
  KEY_L3_ACQUISITION in MART_CLOSING_PURCHASE_INFO; list L4s with a
  null KEY_L3_ACQUISITION

- [ ] Copy the new L2 Legend (rows numbered after the join) into
  Queries\Legend queries.sql

- [ ] Later: full multi-acquisition Purchase Basis (total per L3, or
  acquisition 1 only) — deferred 5 Dec

- [x] App template paths updated to "NEW L3" / "NEW L2" (3 Dec)

- [ ] Decide where L2 models live and their file naming
  (T_Transportation_Vertical has no .Models folder yet)

- [ ] Run log home: SVC_DBT_ROLE has no USAGE on HFC_DATA.ADMIN (confirmed
  3 Dec, BLIN run), so the log is on this PC only. Either grant the role
  that schema, or move the log to the planned INTAKE schema

- [ ] Check speed on a large TB (200k+ rows); lower chunk_rows in
  settings if Excel struggles

- [ ] Later: move the model registry into Snowflake so the team shares
  one list — now planned as the shared `INTAKE.COMPANY_REGISTRY` (see
  Financial Intake Router §11)

- [ ] Intake phase 5: add *Waiting on L4s* / *Ready* statuses from the
  tracker, `auto_refresh` per model, refresh results in the daily digest

- [ ] Find out how L4 model output reaches MART_ACCOUNT_ACTUALS_DETAILS
  (scheduled dbt vs triggered load); it sets how soon a refresh can
  follow an intake

- [ ] Later: hidden in-workbook mapping sheet from the export (planned
  in Model Templates.md)
