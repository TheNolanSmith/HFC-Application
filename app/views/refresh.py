import pandas as pd
import streamlit as st

from core import config, ui
from core.discovery import plan_l3
from core.sources import SqlNotConfigured

ui.header("Refresh models", "Pull the latest TB and Legend exports from Snowflake straight into the workbooks.")

s = ui.settings()
models = ui.models()
l3s = [m for m in models if m.level == "L3"]
l2s = [m for m in models if m.level == "L2"]
by_id = {m.model_id: m for m in models}

mode = st.radio("Pick models by", ["Any L3 (by code)", "L2 group", "Hand-pick"], horizontal=True,
                help="Any L3: pick a company code. If it only has an old v-numbered model, a new-template "
                     "model is created first; after that, runs update the new model.")
selected = []

if mode == "Any L3 (by code)":
    try:
        fresh, _ = ui.freshness()
    except SqlNotConfigured as e:
        st.warning(str(e))
        st.stop()
    names = dict(zip(fresh["L3_CODE"], fresh.get("L3_NAME", fresh["L3_CODE"])))
    codes = st.multiselect(
        "L3 code(s)", sorted(fresh["L3_CODE"].dropna().unique()),
        format_func=lambda c: f"{c} · {names[c]}" if isinstance(names.get(c), str) and names[c].strip() else c,
        placeholder="e.g. BLIN",
    )
    if codes:
        root = config.models_root(s)
        plans = [plan_l3(root, c, s) for c in codes]
        st.dataframe(pd.DataFrame([{
            "L3": p.code,
            "Action": {"update": "Update", "create": "Create new model"}.get(p.action, "Can't run"),
            "What happens": p.describe(),
            "Folder": p.folder.name if p.folder else "",
        } for p in plans]), hide_index=True, width="stretch")
        runnable = [p.code for p in plans if p.can_run]
        if st.button(f"Refresh {len(runnable)} L3 model(s)", type="primary", disabled=not runnable):
            ui.run_refresh([], codes=runnable)
    st.stop()

if not models:
    st.info("No models registered yet. Use **Any L3 (by code)**, or add them on the **Models** page.")
    st.stop()

if mode == "L2 group":
    if not l2s:
        st.info("No L2 models registered.")
        st.stop()
    try:
        fresh, _ = ui.freshness()
    except SqlNotConfigured as e:
        st.warning(str(e))
        st.stop()
    all_codes = fresh["L3_CODE"].tolist()
    g = st.selectbox("L2 group", l2s, format_func=lambda m: f"{m.name}  ({m.l3_codes})")
    codes = set(g.resolve_codes(all_codes))
    members = [m for m in l3s if set(m.resolve_codes(all_codes)) & codes]
    c1, c2 = st.columns(2)
    inc_l3 = c1.checkbox(f"Include its {len(members)} L3 model(s)", value=True)
    inc_l2 = c2.checkbox("Include the L2 itself", value=True)
    selected = (members if inc_l3 else []) + ([g] if inc_l2 else [])
    unregistered = sorted(codes - {c for m in members for c in m.resolve_codes(all_codes)})
    if unregistered:
        st.caption(f"In this group but no L3 model registered: {', '.join(unregistered)}")
else:
    ids = st.multiselect(
        "Models",
        [m.model_id for m in sorted(models, key=lambda m: (m.level != "L3", m.name))],
        format_func=lambda i: f"{by_id[i].level} · {by_id[i].name}",
    )
    selected = [by_id[i] for i in ids]

if selected:
    st.markdown("**Will refresh, in this order:**  " + "  →  ".join(
        f"`{m.level}` {m.name}" for m in sorted(selected, key=lambda m: (m.level != "L3", m.name))))

if st.button(f"Refresh {len(selected)} model(s)", type="primary", disabled=not selected):
    ui.run_refresh(selected)
