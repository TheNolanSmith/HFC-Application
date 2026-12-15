"""Data intake: Excel -> parquet, compared with the old hfc_dbt parquet; optional push to Snowflake (shadow LANDING_APP)."""
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # repo root, for the intake package

from core import ui  # noqa: E402
from intake.load import intake_connection, live_mode, run_intake  # noqa: E402
from intake.push import PushRefused, check_target  # noqa: E402
from intake.runlog import read_local, read_remote  # noqa: E402
from intake.parity_local import old_parquet_dir  # noqa: E402
from intake.settings import intake_settings, load_sources, sharepoint_root  # noqa: E402

ui.header("Data intake", "Excel → parquet, checked against the hfc_dbt pipeline. Replaces hfc_dbt steps ① and ② once proven.")
s = ui.settings()
old_dir = old_parquet_dir(s)
try:
    i = intake_settings(s)
    target = check_target(i)
    target_ok = True
except (PushRefused, ValueError) as e:
    target, target_ok = str(e), False

live = target_ok and live_mode(s)
if live:
    st.warning(f"**Live.** Loads **{target}** as SVC_INTAKE (replaces hfc_dbt 01 + 02), then checks LANDING after the "
               "push against LANDING just before it. Run `dbt build` afterwards as usual. Rollback: hfc_dbt 01 + 02.",
               icon="🟢")
else:
    st.info(f"**Proving mode.** Reads the same Excel as hfc_dbt into the app's own folder and compares every table with "
            f"the parquet hfc_dbt wrote to `{old_dir}`. Read-only for hfc_dbt: keep running it as usual.", icon="🛡️")
if not target_ok:
    st.caption(f"Snowflake push unavailable: {target}")


@st.cache_data(ttl=60, show_spinner="Looking for source files…")
def _file_counts(root: str) -> dict[str, int]:
    return {n: len(src.find_files(Path(root))) for n, src in load_sources().items()}


root = sharepoint_root(s)
catalog = load_sources()
counts = _file_counts(str(root))
st.caption(f"Reading from `{root}` · sources in `config/intake_sources.yaml`")
st.dataframe(
    pd.DataFrame([{"Source": n, "What": c.label, "Files": counts.get(n, 0), "Tables": ", ".join(c.tables)}
                  for n, c in catalog.items()]),
    hide_index=True, width="stretch",
)

with st.form("intake"):
    picked = st.multiselect("Sources", list(catalog), default=list(catalog),
                            format_func=lambda n: f"{n} ({counts.get(n, 0)})")
    c1, c2, c3 = st.columns(3)
    do_compare = c1.checkbox("Check the result", value=True,
                             help="Live: LANDING after vs before the push (Time Travel). Parquet only: vs hfc_dbt's parquet.")
    partial = c2.checkbox("Allow partial loads", value=False,
                          help="Load a source even if some of its files failed. Off = a source loads only when every "
                               "file reads cleanly; a partial TRIAL_BALANCE would drop those companies downstream.")
    do_push = c3.checkbox(f"Load {target if target_ok else 'Snowflake'}", value=live,
                          disabled=bool(s.get("demo_mode")) or not target_ok,
                          help="Live: the normal run. Otherwise optional (shadow LANDING_APP needs "
                               "sql/admin/setup_intake_landing_app.sql run once).")
    go = st.form_submit_button("Run intake", type="primary", disabled=not picked)

if go:
    lines: list[str] = []
    box = st.status(f"Intake: {len(picked)} source(s)…", expanded=True)
    with box:
        area = st.empty()

        def log(msg: str) -> None:
            lines.append(f"{datetime.now():%H:%M:%S}  {msg}")
            area.code("\n".join(lines[-60:]), language=None)

        try:
            src = None
            if do_push:
                src, _ = intake_connection(s)
            run = run_intake(s, picked, do_push=do_push, do_compare=do_compare,
                             allow_partial=partial, log=log, src=src)
        except Exception as e:  # noqa: BLE001
            box.update(label=f"Intake stopped: {e}", state="error")
            st.exception(e)
            st.stop()
        finally:
            if do_push and src is not None:
                src.close()
    good = run.status == "SUCCESS" and (not run.parity or run.all_match)
    box.update(label=f"{run.status} · {run.seconds:.0f}s" + (f" · {run.parity_summary}" if run.parity else ""),
               state="complete" if good else "error", expanded=not good)

    ex = run.extracted
    st.subheader("Sources")
    icon = {"ok": "✅", "partial": "◐", "failed": "❌", "no_files": "·"}
    st.dataframe(pd.DataFrame([{
        "": icon.get(r.status, ""), "Source": r.name, "Files OK": r.files_ok, "Failed": r.files_failed,
        "Rows": ", ".join(f"{t} {n:,}" for t, n in r.rows.items()),
        "Written": ", ".join(t for t in r.tables if t in (run.loaded if do_push else ex.parquet)), "Message": r.message,
    } for r in ex.sources]), hide_index=True, width="stretch")
    errs = ex.errors()
    if errs:
        with st.expander(f"Files that did not load ({len(errs)})", expanded=True):
            st.dataframe(pd.DataFrame(errs), hide_index=True, width="stretch")
    if run.parity:
        st.subheader(("LANDING after the push vs before it" if do_push and live else
                      f"Compared with {i['database']}.{i['compare_schema']}" if do_push else "Compared with the hfc_dbt parquet"))
        pm = {"MATCH": "✅", "DIFFERENT": "≠", "NO_OLD_FILE": "?", "NO_LANDING_TABLE": "?", "ERROR": "❌"}
        pdf = pd.DataFrame(run.parity)
        pdf.insert(0, "", pdf["STATUS"].map(pm))
        st.dataframe(pdf.drop(columns=["COMPARED_WITH"], errors="ignore"), hide_index=True, width="stretch",
                     column_config={"L3_DIFFS": st.column_config.TextColumn("L3s differing (app/old rows)"),
                                    "OLD_LOADED_AT": st.column_config.DatetimeColumn("Old written", format="MMM D, h:mm a")})
        if not run.all_match:
            st.caption("Live: a difference is new or changed data since the last load (expected after files change). "
                       "Parquet mode: expected if the Excel changed after hfc_dbt last ran (see 'Old written').")
    if do_push and live and run.loaded:
        st.success("LANDING loaded. Next: `dbt build` (hfc_dbt, as today).")
    if run.log_error:
        st.info(f"Logged on this PC only — Snowflake log write failed: {run.log_error}")
    st.caption(f"Run {ex.run_id} · parquet in `{ex.out_dir}`")

st.divider()
st.subheader("Recent intake runs")
hist, where = None, "this PC (last runs kept locally)"
if not s.get("demo_mode") and target_ok and st.button("Load from Snowflake log", help="Only runs with Snowflake push are logged there"):
    try:
        src, _ = intake_connection(s)
        try:
            hist, where = read_remote(src, s, 25), f"{i['database']}.{i['log_schema']}.LOAD_RUN"
        finally:
            src.close()
    except Exception as e:  # noqa: BLE001
        st.warning(f"Snowflake log not available: {e}")
if hist is None or hist.empty:
    hist = pd.DataFrame(read_local(25))
if hist.empty:
    st.caption("No intake runs yet.")
else:
    st.caption(f"Source: {where}")
    cols = [c for c in ("STARTED_AT", "STATUS", "TARGET", "SOURCES", "FILES_OK", "FILES_FAILED", "TABLES_PUSHED",
                        "ROWS_PUSHED", "PARITY", "SECONDS", "USER_NAME", "MESSAGE", "RUN_ID") if c in hist.columns]
    st.dataframe(hist[cols], hide_index=True, width="stretch")
