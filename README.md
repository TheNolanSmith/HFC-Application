# HFC-Application

Local desktop app that carries monthly portfolio financials from the inbox to current L3 / L2 models, with as few touch points as possible. Two modules:

| Module | What it does | Status |
|---|---|---|
| **Financial Intake Router** (`intake/`) | Watches `hf-financials@`, matches each file to its L4 model and period, files it, updates the Snowflake reporting tracker, runs the L4 model intake, loads LANDING, sends a daily digest. Uncertain items go to the Inbox review queue. | **Data intake (L4 cleaning files → LANDING) live since 15 Dec 2026**, described below. The inbox side is planned. |
| **Model Refresh** (`app/`) | Writes Snowflake TB exports into the L3 / L2 Excel models. | v0.1, described below |

The reporting tracker links them: once every L4 under an L3 is in, the L3 (then its L2) is ready to refresh. Plans, status and roadmap live in the claude.ai Project **HFC Model Refresher** (start with `HFC-Application Overview.md`).

## Data intake

Replaces the hfc_dbt `01_*` + `02` scripts: reads the L4 cleaning files and the key workbooks (8 sources, 15 tables) into parquet, loads `HFC_DATA.LANDING` as `SVC_INTAKE` in one transaction, then checks LANDING after the load against LANDING just before it. Run **Data intake** in the app, or from the repo folder:

```powershell
python -m intake.load --list     # sources and file counts
python -m intake.load            # extract + load LANDING + check
```

Then run `dbt build` (still from hfc_dbt for now). Sources: `config/intake_sources.yaml`; SQL: `sql/intake/extract/`. Rollback: run the hfc_dbt `01_*` + `02` scripts again.

## Model Refresh

- **Status board**: every registered model, flagged when Snowflake has a newer period or changed data since its last refresh.
- **Refresh**: pulls the TB (and Legend) export and writes it straight into the workbook. Pick models one at a time, by hand, or as an L2 group (its L3s, then the L2).
- **Run log**: who refreshed what, when, through which period, with row counts. Written to Snowflake for the team and to this PC as a fallback.
- **Safety**: each file is backed up before it's written. A run that fails is never saved. A TB export that returns 0 rows is refused. Files that are open in Excel are skipped.

### Refresh any L3 by code

Refresh page → **Any L3 (by code)**, or from PowerShell:

```powershell
.venv\Scripts\python scripts\refresh_model.py BLIN --plan   # what will happen
.venv\Scripts\python scripts\refresh_model.py BLIN          # create-or-update
```

If the company only has an old v-numbered model (e.g. `BLIN_TBv6.0 (Adjusted TB).xlsm`), the first run creates `BLIN_TB (Adjusted TB).xlsx` from the NEW L3 template and loads the TB and Legend; later runs update it. Old files are never touched.

## Install (one time)

1. Put this folder somewhere local, e.g. `C:\Users\nsmith\Projects\HFC-Application`. Don't put it in SharePoint or OneDrive.
2. In PowerShell, from that folder, run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```
3. Double-click **HFC Model Refresh** on your desktop. It opens in your browser in **demo mode**, with fake data and sample workbooks, so you can click through everything safely.

## Go live

1. **Snowflake sign-in** (done on Nolan's PC 8 Dec 2026; only needed on a new PC or after a lost key): run `python scripts\service_login.py create all`, paste the SQL it copies into a Snowsight worksheet and Run All as ACCOUNTADMIN, then `python scripts\service_login.py activate all`. **Settings page**: Set **Models root** to your synced SharePoint folder. Click **Save**, then **Test connection**.
2. **`sql/refresh/` folder**: the export queries (`freshness.sql`, `L3_tb.sql`, `L2_tb.sql`, `L3_legend.sql`, `L2_legend.sql`) are in place. A `<<placeholder>>` left in one stops that step; the Settings page shows which files are ready.
3. **Settings → Workbook layouts**: confirm the sheet name, header row, first data column and formula columns for the L3 and L2 TB and Legend sheets. Formula columns are filled down from the first data row to the new last row.
4. **Models page**: add each L3 and L2 workbook. Use **Scan** to list the files under models root. For an L2, set `l3_codes` to `prefix:A`, or to a list like `ARCH, JEDT`.
5. Turn off **Demo mode** and save.
6. **Data intake**: needs `connections.intake` (SVC_INTAKE, from step 1). Loading LANDING also needs `intake.target_schema: LANDING` and `intake.allow_landing_writes: true` in `config\settings.yaml`; without them a run only writes parquet.

## How writing works

The app uses xlwings to run a private, hidden copy of Excel, so pivots, slicers, named ranges and macros stay intact. It works in this order:

1. Turns calculation to manual.
2. Clears the old data block. Values only; headers and formats are left alone.
3. Writes the new data in 50k-row chunks.
4. Fills the formula columns down.
5. Resizes the Excel Table, if you set one.
6. Runs RefreshAll and recalculates.
7. Saves.

## Troubleshooting

- **OLE error 0x800ac472 / "Excel stopped responding"**: the hidden Excel hit a pop-up nobody can see, usually from the template (circular reference warning, repair prompt, links prompt). Open the template yourself, clear the prompt, save. Set `excel.visible: true` in settings to watch a run.
- **"Excel cannot access the file"**: another Excel (often a leftover from a failed run) or OneDrive sync is holding the model. End stray Excel processes in Task Manager, let sync finish, retry. If a failed first run left `<CODE>_TB (Adjusted TB).xlsx` behind, delete it so the app recreates it from the template.
- **Code changes**: quit the app and reopen it from the desktop icon; a running app keeps the old code.

## Repo layout

```
app/        Streamlit UI only: Home.py, ui.py, views/
core/       Model Refresh engine (settings, Snowflake source, registry, discovery, Excel writer, refresh, run log)
intake/     Financial Intake Router (headless): extract -> push -> parity -> run log
scripts/    PowerShell entry points: refresh_model.py, service_login.py
sql/        refresh/ (export queries), intake/ (extract + log DDL), admin/ (Snowflake setup)
config/     settings + model registry (settings.yaml, models.csv are local only)
assets/     desktop icon
tests/      python -m pytest tests
data/       local only: logs, intake runs, backups (git-ignored)
```

## Updating

Pull the latest code, then re-run `install.ps1`. It never overwrites `config\settings.yaml`.

## Tests

```powershell
.venv\Scripts\python -m pytest tests
```
