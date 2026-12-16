import pandas as pd
import streamlit as st

import ui
from core import config
from core.discovery import industry_by_letter, letter_folders, plan_l2, plan_l3, template_for, vertical_folder, vertical_name
from core.sources import SqlNotConfigured

ui.header("Refresh models", "Pull the latest TB and Legend exports from Snowflake straight into the workbooks.")

s = ui.settings()
models = ui.models()
l2s = [m for m in models if m.level == "L2"]
by_id = {m.model_id: m for m in models}

mode = st.radio("Pick models by", ["Any L3 (by code)", "Any L2 (by letter or list)", "Hand-pick"], horizontal=True,
                help="Any L3: pick company codes. Any L2: pick a sector letter (every L3 starting with it) or a "
                     "list of L3 codes. A model that doesn't exist yet is created from the template first; "
                     "after that, runs update it.")
selected = []


def _label(c, names):
    n = names.get(c)
    return f"{c} · {n}" if isinstance(n, str) and n.strip() else c


if mode != "Hand-pick":
    try:
        fresh, _ = ui.freshness()
    except SqlNotConfigured as e:
        st.warning(str(e))
        st.stop()
    names = dict(zip(fresh["L3_CODE"], fresh.get("L3_NAME", fresh["L3_CODE"])))
    all_codes = sorted(fresh["L3_CODE"].dropna().unique())
    root = config.models_root(s)
    lfolders = letter_folders(s, root)
    industries = industry_by_letter(fresh, sorted({c[0].upper() for c in all_codes} | set(lfolders)))

if mode == "Any L3 (by code)":
    codes = st.multiselect("L3 code(s)", all_codes, format_func=lambda c: _label(c, names), placeholder="e.g. BLIN")
    if codes:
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

if mode == "Any L2 (by letter or list)":
    by = st.radio("Group", ["By letter", "By list of L3 codes"], horizontal=True, label_visibility="collapsed")
    if by == "By letter":
        counts = {p: sum(c.upper().startswith(p) for c in all_codes)
                  for p in sorted({c[0].upper() for c in all_codes} | set(lfolders))}
        counts = {p: n for p, n in counts.items() if n}

        def _letter(x):
            v = vertical_folder(root, x)
            n = industries.get(x) or (vertical_name(v, x) if v else "")
            return f"{x} · {n} · {counts[x]} L3s" if n else f"{x} · {counts[x]} L3s"

        letters = st.multiselect("Letter(s)", list(counts), format_func=_letter, placeholder="e.g. E",
                                 help="Every L3 code starting with the letter goes into the L2, saved in that letter's "
                                      "Industry folder.")
        name = st.text_input("Group name (file: HFC_Model - <name>.xlsx)", "",
                             placeholder="Blank = the letter's industry name (as on the Legend)",
                             help="Needed when you pick more than one letter or the letter has no vertical folder.")
        group_codes = None
    else:
        saved = [m for m in l2s if not m.is_prefix_rule]
        pick = st.selectbox("Saved group", [None] + saved, format_func=lambda m: "—" if m is None else m.name) \
            if saved else None
        group_codes = st.multiselect("L3 codes", all_codes, default=pick.resolve_codes(all_codes) if pick else [],
                                     format_func=lambda c: _label(c, names), placeholder="e.g. MFMF, MFHE")
        name = st.text_input("Group name (file: HFC_Model - <name>.xlsx)", pick.name if pick else "")
        letters = None
    if not (letters or group_codes):
        st.stop()

    plan = plan_l2(root, s, all_codes, letters=letters, codes=group_codes, name=name,
                   registered=ui.models(active_only=False), industries=industries)
    st.dataframe(pd.DataFrame([{
        "L2": plan.name,
        "Action": {"update": "Update", "create": "Create new model"}.get(plan.action, "Can't run"),
        "What happens": plan.describe(),
        "File": str(plan.target) if plan.target else "",
    }]), hide_index=True, width="stretch")
    if plan.codes:
        st.caption(f"{len(plan.codes)} L3s: " + ", ".join(plan.codes))

    c1, c2 = st.columns(2)
    rebuild = c1.checkbox("Start from a fresh L2 template", value=False, disabled=plan.action != "update" or template_for(s, "L2") is None,
                          help="Backs up the current L2, replaces it with a new copy of the L2 template, then "
                               "loads it. If the run fails the old file is put back.")
    with_l3 = c2.checkbox(f"Refresh its {len(plan.codes)} L3 models first", value=False,
                          help="The L2 reads Snowflake directly, so this is only to bring the L3 workbooks "
                               "up to date in the same run. L3s with no company folder are skipped.")
    l3_run = []
    if with_l3 and plan.codes:
        l3_plans = [plan_l3(root, c, s) for c in plan.codes]
        l3_run = [p.code for p in l3_plans if p.can_run]
        skip = [p.code for p in l3_plans if not p.can_run]
        new = [p.code for p in l3_plans if p.action == "create"]
        st.caption(f"L3s: {len(l3_run) - len(new)} update, {len(new)} create"
                   + (f", skipped (no folder/template): {', '.join(skip)}" if skip else ""))
    label = f"Refresh L2 {plan.name}" + (f" + {len(l3_run)} L3s" if l3_run else "")
    if st.button(label, type="primary", disabled=not plan.can_run):
        ui.run_refresh([], l2_plan=plan, l2_rebuild=rebuild, l2_with_l3s=l3_run)
    st.stop()

if not models:
    st.info("No models registered yet. Use **Any L3** or **Any L2**, or add them on the **Models** page.")
    st.stop()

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
