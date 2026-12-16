from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from openpyxl import load_workbook

from core import config, demo, registry, refresh_log, status
from core.config import SheetLayout
from core.excel_writer import OpenpyxlWriter, WorkbookLocked, assert_not_open, col_range, to_rows
from core.refresh import refresh_models
from core.registry import Model
from core.sources import DemoSource, SqlNotConfigured, read_sql


CODES = ["ARCH", "ADOO", "ARRT", "JEDT"]


def test_prefix_rule_and_list():
    assert Model("x", "L2", "g", "prefix:A", "f").resolve_codes(CODES) == ["ADOO", "ARCH", "ARRT"]
    assert Model("x", "L2", "g", "prefix: A, J", "f").resolve_codes(CODES) == ["ADOO", "ARCH", "ARRT", "JEDT"]
    assert Model("x", "L2", "g", "jedt; arch", "f").resolve_codes(CODES) == ["JEDT", "ARCH"]
    assert Model("x", "L3", "c", "ARCH", "f").resolve_codes(CODES) == ["ARCH"]


def test_registry_validation():
    df = pd.DataFrame([
        ["a", "L3", "A", "ARCH,JEDT", "a.xlsx", True, ""],
        ["a", "L9", "B", "", "", True, ""],
    ], columns=registry.COLUMNS)
    errs = " | ".join(registry.validate(df))
    assert "single L3 code" in errs and "Duplicate" in errs and "L3 or L2" in errs and "blank" in errs


def test_registry_roundtrip(tmp_path):
    df = pd.DataFrame([["a", "L3", "A", "ARCH", "a.xlsx", False, ""]], columns=registry.COLUMNS)
    registry.save_frame(df, tmp_path / "m.csv")
    assert registry.load_models(tmp_path / "m.csv") == []
    assert len(registry.load_models(tmp_path / "m.csv", active_only=False)) == 1


def test_col_range_and_rows():
    assert col_range("A:R") == (1, 18)
    assert col_range("") is None
    rows = to_rows(pd.DataFrame({"d": [date(2026, 1, 31)], "n": [float("nan")], "s": ["x"]}))
    assert rows == [[datetime(2026, 1, 31), None, "x"]]


def test_placeholder_sql_is_rejected(tmp_path, monkeypatch):
    import core.sources as src
    monkeypatch.setattr(src, "REFRESH_SQL_DIR", tmp_path)
    (tmp_path / "freshness.sql").write_text("SELECT * FROM <<YOUR_TABLE>>")
    with pytest.raises(SqlNotConfigured):
        src.read_sql("freshness")


def test_lock_detection(tmp_path):
    p = tmp_path / "Model.xlsx"
    p.write_bytes(b"x")
    assert_not_open(p)
    (tmp_path / "~$Model.xlsx").write_bytes(b"x")
    with pytest.raises(WorkbookLocked):
        assert_not_open(p)


def _status_row(through, loaded, fresh_period, fresh_loaded, tmp_path):
    f = tmp_path / "m.xlsx"
    f.write_bytes(b"x")
    m = Model("m", "L3", "M", "ARCH", str(f))
    fresh = pd.DataFrame({"L3_CODE": ["ARCH"], "L3_NAME": ["A"], "LATEST_PERIOD": [fresh_period],
                          "LAST_LOADED_AT": [pd.Timestamp(fresh_loaded)]})
    last = pd.DataFrame(
        [{"MODEL_ID": "m", "THROUGH_PERIOD": through, "DATA_LOADED_AT": pd.Timestamp(loaded),
          "FINISHED_AT": pd.Timestamp(loaded), "USER_NAME": "n"}]
    ).set_index("MODEL_ID") if through else pd.DataFrame().rename_axis("MODEL_ID")
    return status.model_status(m, fresh, last, tmp_path)["Status"]


def test_status_logic(tmp_path):
    oct31, sep30 = date(2026, 10, 31), date(2026, 9, 30)
    t0 = datetime(2026, 11, 1, 8)
    assert _status_row(None, None, oct31, t0, tmp_path) == "Never refreshed"
    assert _status_row(sep30, t0, oct31, t0, tmp_path) == "New period"
    assert _status_row(oct31, t0, oct31, t0 + timedelta(hours=1), tmp_path) == "Updated data"
    assert _status_row(oct31, t0, oct31, t0, tmp_path) == "Current"


def test_end_to_end_demo(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "DEMO_DIR", tmp_path / "models")
    monkeypatch.setattr(demo, "DEMO_REGISTRY_FILE", tmp_path / "models.csv")
    demo.ensure_demo(reset=True)
    settings = config.load_settings(tmp_path / "none.yaml")
    settings["demo_mode"] = True
    settings["paths"]["backups_dir"] = str(tmp_path / "bk")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)  # models_root -> tmp/demo_models
    import core.refresh as rf
    monkeypatch.setattr(rf, "models_root", lambda s: tmp_path / "models")

    models = registry.load_models(tmp_path / "models.csv")
    log = refresh_log.RefreshLog(settings, db=tmp_path / "log.db")
    src = DemoSource()
    results = refresh_models(models, settings, src, log, log=lambda m: None)
    by_id = {r.model.model_id: r for r in results}

    assert not by_id["L3_GONE"].ok and "not found" in by_id["L3_GONE"].record.MESSAGE
    arch = by_id["L3_ARCH"]
    assert arch.ok and arch.record.TB_ROWS == 12 * 7
    l2a = by_id["L2_A"]
    assert l2a.ok and l2a.record.L3_CODES == "ADOO,ARCH,ARRT"

    wb = load_workbook(tmp_path / "models" / "L3/ARCH_TB (Adjusted TB).xlsx")
    tb = wb["TB"]
    assert tb["A2"].value == "ARCH" and tb["A85"].value == "ARCH" and tb["A86"].value is None
    assert wb["Legend"]["B2"].value == "Archer Wire"
    assert list((tmp_path / "bk" / "L3_ARCH").glob("*.xlsx"))

    # second run with fewer rows clears leftovers
    small = DemoSource()
    small.export = lambda level, section, codes: pd.DataFrame({"L3_CODE": ["ARCH"], "PERIOD_END_DATE": [date(2026, 10, 31)]}) if section == "tb" else None
    refresh_models([m for m in models if m.model_id == "L3_ARCH"], settings, small, log, log=lambda m: None)
    tb = load_workbook(tmp_path / "models" / "L3/ARCH_TB (Adjusted TB).xlsx")["TB"]
    assert tb["A3"].value is None and tb["C2"].value is None and tb["A2"].value == "ARCH"

    hist = log.read()[0]
    assert len(hist) == len(models) + 1
    board = status.board(models, src.freshness(), log.last_success(), tmp_path / "models")
    assert board.iloc[0]["Status"] == "Missing file"
    assert set(board["Status"]) <= set(status.STATUS_ORDER)


def test_refuses_empty_tb(tmp_path, monkeypatch):
    f = tmp_path / "m.xlsx"
    demo._make_workbook(f, "L3")
    settings = config.load_settings(tmp_path / "none.yaml")
    settings["demo_mode"] = True
    settings["paths"]["backups_dir"] = str(tmp_path / "bk")
    src = DemoSource()
    src.export = lambda *a: pd.DataFrame(columns=["L3_CODE"])
    res = refresh_models([Model("m", "L3", "M", "ARCH", str(f))], settings, src,
                         refresh_log.RefreshLog(settings, db=tmp_path / "l.db"), log=lambda m: None)
    assert not res[0].ok and "0 rows" in res[0].record.MESSAGE


def test_dbt_profile(tmp_path, monkeypatch):
    from core.sources import SnowflakeSource, dbt_profile_settings

    p = tmp_path / "profiles.yml"
    p.write_text("""hfc_dbt:
  outputs:
    dev:
      type: snowflake
      account: acct-1
      user: SVC
      private_key_path: "C:/k/rsa_key.p8"
      private_key_passphrase: "{{ env_var('PP', 'fallback') }}"
      role: R
      database: DB
      warehouse: WH
      schema: CORE
  target: dev
""")
    s = dbt_profile_settings({"dbt_profiles_path": str(p)})
    assert s["account"] == "acct-1" and s["authenticator"] == "snowflake_jwt" and s["_key_pwd"] == "fallback"
    kw = SnowflakeSource({"authenticator": "dbt_profile", "dbt_profiles_path": str(p),
                          "schema": "MARTS", "warehouse": ""})._connect_kwargs()
    assert kw["schema"] == "MARTS" and kw["warehouse"] == "WH" and kw["private_key_file_pwd"] == "fallback"
    assert kw["authenticator"] == "SNOWFLAKE_JWT" and "_key_pwd" not in kw


def test_hash_based_status(tmp_path):
    f = tmp_path / "m.xlsx"
    f.write_bytes(b"x")
    m = Model("m", "L3", "M", "ARCH", str(f))
    from core.refresh import combined_hash

    def fresh(h):
        return pd.DataFrame({"L3_CODE": ["ARCH"], "L3_NAME": [None], "LATEST_PERIOD": [date(2026, 10, 31)],
                             "LAST_LOADED_AT": [pd.NaT], "DATA_HASH": [h]})
    last = pd.DataFrame([{"MODEL_ID": "m", "THROUGH_PERIOD": date(2026, 10, 31), "DATA_LOADED_AT": pd.NaT,
                          "FINISHED_AT": pd.Timestamp("2026-11-01"), "USER_NAME": "n",
                          "DATA_HASH": combined_hash(fresh("111"))}]).set_index("MODEL_ID")
    assert status.model_status(m, fresh("111"), last, tmp_path)["Status"] == "Current"
    assert status.model_status(m, fresh("222"), last, tmp_path)["Status"] == "Updated data"


def test_comment_only_sql_is_off(tmp_path, monkeypatch):
    import core.sources as src
    monkeypatch.setattr(src, "REFRESH_SQL_DIR", tmp_path)
    (tmp_path / "L3_legend.sql").write_text("-- off\n-- nothing here\n")
    assert src.read_sql("L3_legend") is None


def test_sql_in_and_export_rendering():
    from core.sources import SnowflakeSource, sql_in
    assert sql_in(["IVIK"]) == "('IVIK')"
    assert sql_in(["MFMF", "MFHE"]) == "('MFMF', 'MFHE')"
    with pytest.raises(ValueError):
        sql_in(["A'; DROP TABLE x;--"])
    seen = {}
    src = SnowflakeSource({})
    src.query = lambda sql, params=None: seen.setdefault("sql", sql) and pd.DataFrame()
    src.export("L2", "tb", ["MFMF", "MFHE"])
    assert "WHERE L3 IN ('MFMF', 'MFHE')" in seen["sql"] and "%(" not in seen["sql"]


def test_discovery_and_create_from_template(tmp_path, monkeypatch):
    from core import discovery
    root = tmp_path / "Company Financials"
    (root / "IVIK_Viking_Plastics" / ".Models").mkdir(parents=True)
    (root / "IVIK_Viking_Plastics" / ".Models" / "IVIK_TBv6.0 (Adjusted TB).xlsm").write_bytes(b"x")
    (root / "TJED_JED_Transportation").mkdir()
    fresh = pd.DataFrame({"L3_CODE": ["IVIK", "TJED", "ZZZZ"], "L3_NAME": None,
                          "LATEST_PERIOD": [date(2026, 10, 31), date(2025, 1, 31), date(2026, 10, 31)],
                          "LAST_LOADED_AT": pd.NaT, "DATA_HASH": ["a", "b", "c"]})
    scan = discovery.discover_l3(root, fresh).set_index("L3")
    assert scan.loc["IVIK", "Model"] == "will create from template"
    assert "IVIK_TBv6.0" in scan.loc["IVIK", "Old versions"]
    assert scan.loc["IVIK", "Active"] and not scan.loc["TJED", "Active"] and scan.loc["ZZZZ", "Folder"] == ""
    assert scan.loc["IVIK", "name"] == "Viking Plastics"

    tmpl = tmp_path / "XXXX_TB (Adjusted TB) NEWNEW.xlsx"
    demo._make_workbook(tmpl, "L3")
    from openpyxl import load_workbook as lw
    wb = lw(tmpl); wb["Legend"]["A2"] = "Sample Co"; wb["Legend"]["H2"] = "=MINIFS(TB!A:A,TB!C:C,F2)"; wb.save(tmpl)
    settings = config.load_settings(tmp_path / "none.yaml")
    settings.update(demo_mode=True)
    settings["paths"].update(l3_template=str(tmpl), backups_dir=str(tmp_path / "bk"))
    monkeypatch.setattr("core.refresh.models_root", lambda s: root)
    m = Model("L3_IVIK", "L3", "Viking", "IVIK", scan.loc["IVIK", "file_path"])
    st_row = status.model_status(m, fresh, pd.DataFrame().rename_axis("MODEL_ID"), root, can_create=True)
    assert st_row["Status"] == "New model"
    src = DemoSource()
    real_export = src.export
    src.export = lambda level, section, codes: None if section == "legend" else real_export(level, section, codes)
    res = refresh_models([m], settings, src, refresh_log.RefreshLog(settings, db=tmp_path / "l.db"),
                         fresh=fresh, log=lambda x: None)
    assert res[0].ok and "New model" in res[0].record.MESSAGE
    out = lw(root / "IVIK_Viking_Plastics/.Models/IVIK_TB (Adjusted TB).xlsx")
    assert out["Legend"]["A2"].value is None and out["Legend"]["H2"].value.startswith("=")


def test_versioned_names():
    from core.discovery import is_versioned
    assert is_versioned("BLIN_TBv6.0 (Adjusted TB).xlsm")
    assert is_versioned("BLIN_TBv6.0 (Adjusted TB) - Tim.xlsm")
    assert is_versioned("XXXX_TBv1.0 (Adjusted TB) OLD L3.xlsm")
    assert not is_versioned("BLIN_TB (Adjusted TB).xlsx")
    assert not is_versioned("XXXX_TB (Adjusted TB) NEW L3.xlsx")


def test_pick_by_code_create_then_update(tmp_path, monkeypatch):
    """BLIN case: only old v6.0 models -> first run creates the new model, later runs update it,
    and a missing new model is recreated. Old files are never touched."""
    from core import discovery
    from core.refresh import refresh_l3_codes
    root = tmp_path / "Company Financials"
    models_dir = root / "BLIN_Linstol" / ".Models"
    models_dir.mkdir(parents=True)
    for n in ("BLIN_TBv6.0 (Adjusted TB).xlsm", "BLIN_TBv6.0 (Adjusted TB) - Tim.xlsm"):
        (models_dir / n).write_bytes(b"old")
    tdir = tmp_path / "Model Templates"
    demo._make_workbook(tdir / "XXXX_TB (Adjusted TB) NEW L3.xlsx", "L3")

    settings = config.load_settings(tmp_path / "none.yaml")
    settings.update(demo_mode=True)
    # stale pre-rename name on purpose: the NEW L3 file in the same folder is found instead
    settings["paths"].update(l3_template=str(tdir / "XXXX_TB (Adjusted TB) NEWNEW.xlsx"),
                             backups_dir=str(tmp_path / "bk"))
    monkeypatch.setattr("core.refresh.models_root", lambda s: root)
    reg = tmp_path / "models.csv"

    plan = discovery.plan_l3(root, "blin", settings)
    assert plan.action == "create" and plan.name == "Linstol"
    assert plan.target.name == "BLIN_TB (Adjusted TB).xlsx" and len(plan.old_files) == 2

    fresh = pd.DataFrame({"L3_CODE": ["BLIN"], "L3_NAME": ["Linstol"], "LATEST_PERIOD": [date(2026, 10, 31)],
                          "LAST_LOADED_AT": pd.NaT, "DATA_HASH": ["h"]})
    src = DemoSource()
    src.export = lambda level, section, codes: (
        pd.DataFrame({"L3_CODE": ["BLIN"] * 3, "PERIOD_END_DATE": [date(2026, 10, 31)] * 3}) if section == "tb" else None)
    log = refresh_log.RefreshLog(settings, db=tmp_path / "l.db")

    def run():
        return refresh_l3_codes(["BLIN"], settings, src, log, fresh=fresh, log=lambda x: None,
                                registered=registry.load_models(reg, active_only=False), registry_path=reg)

    r1 = run()[0]
    new = models_dir / "BLIN_TB (Adjusted TB).xlsx"
    assert r1.ok and "New model" in r1.record.MESSAGE and new.exists()
    assert (models_dir / "BLIN_TBv6.0 (Adjusted TB).xlsm").read_bytes() == b"old"
    rows = registry.load_frame(reg)
    assert rows.loc[0, "model_id"] == "L3_BLIN" and rows.loc[0, "file_path"].endswith("BLIN_TB (Adjusted TB).xlsx")
    assert load_workbook(new)["TB"]["A4"].value == "BLIN"

    assert discovery.plan_l3(root, "BLIN", settings).action == "update"
    r2 = run()[0]
    assert r2.ok and "New model" not in r2.record.MESSAGE
    assert list((tmp_path / "bk" / "L3_BLIN").glob("*BLIN_TB (Adjusted TB).xlsx"))
    assert len(registry.load_frame(reg)) == 1

    new.unlink()
    r3 = run()[0]
    assert r3.ok and "New model" in r3.record.MESSAGE and new.exists()


def test_refuses_versioned_target(tmp_path):
    f = tmp_path / "BLIN_TBv6.0 (Adjusted TB).xlsm"
    f.write_bytes(b"old")
    settings = config.load_settings(tmp_path / "none.yaml")
    settings.update(demo_mode=True)
    res = refresh_models([Model("L3_BLIN", "L3", "Linstol", "BLIN", str(f))], settings, DemoSource(),
                         refresh_log.RefreshLog(settings, db=tmp_path / "l.db"), log=lambda m: None)
    assert not res[0].ok and "old-style" in res[0].record.MESSAGE and f.read_bytes() == b"old"


def test_legend_sql_is_on_and_rendered():
    from core.sources import SnowflakeSource
    for level in ("L3", "L2"):
        assert read_sql(f"{level}_legend") is not None
        seen = {}
        src = SnowflakeSource({})
        src.query = lambda sql, params=None: seen.setdefault("sql", sql) and pd.DataFrame()
        src.export(level, "legend", ["BLIN"])
        assert "L3 IN ('BLIN')" in seen["sql"] and "%(" not in seen["sql"]


def test_legend_written_with_formulas_and_empty_export_keeps_it(tmp_path):
    f = tmp_path / "BLIN_TB (Adjusted TB).xlsx"
    demo._make_workbook(f, "L3")
    settings = config.load_settings(tmp_path / "none.yaml")
    settings.update(demo_mode=True)
    settings["paths"]["backups_dir"] = str(tmp_path / "bk")
    m = Model("L3_BLIN", "L3", "Linstol", "BLIN", str(f))
    tb = pd.DataFrame({"DATE": [date(2026, 11, 30)], "L3": ["BLIN"], "L4": ["LI"]})
    legend = pd.DataFrame({
        "INDUSTRY_NAME": ["SVC", "SVC"], "GEOGRAPHY": ["MO", "MO"], "L3_COMPANY": ["Linstol"] * 2,
        "L4_COMPANY": ["Linstol", "Matrix"], "L3": ["BLIN"] * 2, "L4": ["LI", "MX"],
        "Financial Start": ["=MINIFS(TB!$A:$A,TB!$C:$C,F2)", "=MINIFS(TB!$A:$A,TB!$C:$C,F3)"],
        "Financial End": ["=MAXIFS(TB!$A:$A,TB!$C:$C,F2)", "=MAXIFS(TB!$A:$A,TB!$C:$C,F3)"],
        "PURCHASE_DATE": [date(2024, 5, 1), None]})
    src = DemoSource()
    src.export = lambda level, section, codes: tb if section == "tb" else legend
    log = refresh_log.RefreshLog(settings, db=tmp_path / "l.db")
    r = refresh_models([m], settings, src, log, log=lambda x: None)[0]
    assert r.ok and r.record.LEGEND_ROWS == 2
    ws = load_workbook(f)["Legend"]
    assert ws["D3"].value == "Matrix" and ws["G3"].value == "=MINIFS(TB!$A:$A,TB!$C:$C,F3)"

    src.export = lambda level, section, codes: tb if section == "tb" else legend.iloc[0:0]
    msgs = []
    r = refresh_models([m], settings, src, log, log=msgs.append)[0]
    assert r.ok and any("Legend export returned 0 rows" in x for x in msgs)
    assert load_workbook(f)["Legend"]["D3"].value == "Matrix"


def test_log_values_are_plain_for_snowflake():
    import numpy as np
    rec = refresh_log.RunRecord("L3_X", "X", "L3", "X", "x.xlsx", datetime(2026, 12, 8, 9, 0))
    rec.DATA_LOADED_AT = pd.NaT
    rec.TB_ROWS = np.int64(6233)
    rec.THROUGH_PERIOD = date(2026, 9, 30)
    rec.finish("SUCCESS")
    row = [refresh_log._plain(v) for v in rec.row()]
    d = dict(zip(refresh_log.FIELDS, row))
    assert d["DATA_LOADED_AT"] is None
    assert type(d["TB_ROWS"]) is int and d["TB_ROWS"] == 6233
    assert d["THROUGH_PERIOD"] == date(2026, 9, 30)
    assert refresh_log._plain(pd.Timestamp("2026-12-08 10:00", tz="UTC")).tzinfo is None



def test_l2_by_letter_create_update_rebuild(tmp_path, monkeypatch):
    """Any L2 by letter: E -> every L3 starting with E, file in the E vertical's .Models, created from the
    L2 template, then updated, then rebuilt from a fresh template; a failed rebuild puts the old file back."""
    from core import discovery
    from core.refresh import refresh_l2_group
    root = tmp_path / "Company Financials"
    (root / "E_Energy_Vertical").mkdir(parents=True)
    (root / "EABC_Alpha" / ".Models").mkdir(parents=True)
    tdir = tmp_path / "Model Templates"
    demo._make_workbook(tdir / "HFC_Model - (insert group name) NEW L2.xlsx", "L2")
    settings = config.load_settings(tmp_path / "none.yaml")
    settings.update(demo_mode=True)
    # stale configured name on purpose: the * NEW L2 file in the same folder is found instead
    settings["paths"].update(l2_template=str(tdir / "old name.xlsx"), l3_template="",
                             backups_dir=str(tmp_path / "bk"))
    monkeypatch.setattr("core.refresh.models_root", lambda s: root)
    all_codes = ["EABC", "EXYZ", "TJED"]
    fresh = pd.DataFrame({"L3_CODE": all_codes, "L3_NAME": None, "LATEST_PERIOD": [date(2026, 10, 31)] * 3,
                          "LAST_LOADED_AT": pd.NaT, "DATA_HASH": ["a", "b", "c"]})
    reg = tmp_path / "models.csv"
    seen = []

    def export(level, section, codes):
        if section != "tb":
            return None
        seen.append((level, tuple(codes)))
        return pd.DataFrame({"L3": list(codes), "DATE": [date(2026, 10, 31)] * len(codes)})

    src = DemoSource()
    src.export = export
    log = refresh_log.RefreshLog(settings, db=tmp_path / "l.db")

    def plan():
        return discovery.plan_l2(root, settings, all_codes, letters=["e"],
                                 registered=registry.load_models(reg, active_only=False))

    def run(p, **kw):
        return refresh_l2_group(p, settings, src, log, fresh=fresh, log=lambda x: None,
                                registered=registry.load_models(reg, active_only=False), registry_path=reg, **kw)

    p1 = plan()
    target = root / "E_Energy_Vertical" / ".Models" / "HFC_Model - Energy.xlsx"
    assert (p1.action, p1.model_id, p1.name, p1.rule, p1.codes, p1.target) == \
        ("create", "L2_E", "Energy", "prefix:E", ["EABC", "EXYZ"], target)

    r1 = run(p1)
    assert [r.ok for r in r1] == [True] and "New model" in r1[0].record.MESSAGE and target.exists()
    assert seen[-1] == ("L2", ("EABC", "EXYZ"))
    assert load_workbook(target)["TB"]["A3"].value == "EXYZ"
    row = registry.load_frame(reg).iloc[0]
    assert (row.model_id, row.level, row.l3_codes) == ("L2_E", "L2", "prefix:E")

    p2 = plan()
    assert p2.action == "update" and p2.target == target
    r2 = run(p2)
    assert r2[0].ok and "New model" not in r2[0].record.MESSAGE

    # rebuild: a marker added to the live file is gone afterwards; backup kept
    wb = load_workbook(target); wb["Spread"]["Z1"] = "hand edit"; wb.save(target)
    r3 = run(plan(), rebuild=True)
    assert r3[0].ok and "Rebuilt" in r3[0].record.MESSAGE
    assert load_workbook(target)["Spread"]["Z1"].value is None
    assert list((tmp_path / "bk" / "L2_E").glob("*HFC_Model - Energy.xlsx"))

    # failed rebuild restores the previous file
    wb = load_workbook(target); wb["Spread"]["Z1"] = "keep me"; wb.save(target)
    src.export = lambda level, section, codes: pd.DataFrame() if section == "tb" else None
    r4 = run(plan(), rebuild=True)
    assert not r4[0].ok and load_workbook(target)["Spread"]["Z1"].value == "keep me"
    src.export = export

    # with its L3s first: EABC has a folder (created from L3 template), EXYZ has none (skipped)
    demo._make_workbook(tdir / "XXXX_TB (Adjusted TB) NEW L3.xlsx", "L3")
    settings["paths"]["l3_template"] = str(tdir / "XXXX_TB (Adjusted TB) NEW L3.xlsx")
    r5 = run(plan(), l3_codes=["EABC"])
    assert [(r.model.level, r.ok) for r in r5] == [("L3", True), ("L2", True)]
    assert set(registry.load_frame(reg)["model_id"]) == {"L2_E", "L3_EABC"}


def test_l2_by_list_and_placement(tmp_path):
    from core import discovery
    root = tmp_path / "CF"
    (root / "T_Transportation_Vertical").mkdir(parents=True)
    (root / "T_Transportation_Vertical" / ".Models").mkdir()
    (root / "T_Transportation_Vertical" / ".Models" / "HFoC_Group_Model - Transportation.xlsm").write_bytes(b"x")
    tmpl = tmp_path / "HFC_Model - (insert group name) NEW L2.xlsx"
    demo._make_workbook(tmpl, "L2")
    s = {"paths": {"l2_template": str(tmpl)}}
    codes = ["TJED", "TPRM", "MFMF", "MFHE", "EABC"]

    fresh = pd.DataFrame({"L3_CODE": ["TJED", "TPRM", "MFMF", "MFHE"],
                          "INDUSTRY_NAME": ["Transportation", "Transportation", "Manufacturing", None]})
    ind = discovery.industry_by_letter(fresh)
    assert ind == {"T": "Transportation", "M": "Manufacturing"}
    assert discovery.plan_l2(root, s, codes, letters=["T"], industries=ind).target.name == \
        "HFC_Model - Transportation.xlsx"
    assert discovery.plan_l2(root, s, codes, letters=["T"], name="Fleet", industries=ind).name == "Fleet"

    # Industry letter folders: E -> 'E - Equipment Rental', RE -> 'RE - Real Estate' (R doesn't match RE)
    ind_dir = tmp_path / "HFC Financial Models" / "Industry"
    for n in ("E - Equipment Rental", "RE - Real Estate", "T - Transportation"):
        (ind_dir / n).mkdir(parents=True)
    s2 = {"paths": {"l2_template": str(tmpl), "l2_dir": str(ind_dir.parent), "l2_letter_dir": str(ind_dir)}}
    codes2 = codes + ["REAB", "RXYZ"]
    assert set(discovery.letter_folders(s2)) == {"E", "RE", "T"}
    p = discovery.plan_l2(root, s2, codes2, letters=["E"], industries={"E": "Equipment Rental"})
    assert p.target == ind_dir / "E - Equipment Rental" / "HFC_Model - Equipment Rental.xlsx"
    p = discovery.plan_l2(root, s2, codes2, letters=["RE"])
    assert p.codes == ["REAB"] and p.target == ind_dir / "RE - Real Estate" / "HFC_Model - Real Estate.xlsx"
    p = discovery.plan_l2(root, s2, codes2, letters=["R"], name="R group")
    assert p.target == ind_dir.parent / "HFC_Model - R group.xlsx"
    p = discovery.plan_l2(root, s2, codes2, codes=["TJED", "MFMF"], name="Mix")
    assert p.target == ind_dir.parent / "HFC_Model - Mix.xlsx"
    (ind_dir / "T - Transportation" / "HFC_Model - Trans Old.xlsx").write_bytes(b"x")
    p = discovery.plan_l2(root, s2, codes2, letters=["T"], industries=ind)
    assert p.action == "update" and p.target.name == "HFC_Model - Trans Old.xlsx"
    assert discovery.industry_by_letter(fresh, ["T", "RE"]) == {"T": "Transportation"}

    p = discovery.plan_l2(root, s, codes, codes=["tjed", "TPRM"], name="Trucking")
    assert p.action == "create" and p.rule == "TJED, TPRM" and p.model_id == "L2_TRUCKING"
    assert p.target == root / "T_Transportation_Vertical/.Models/HFC_Model - Trucking.xlsx"
    assert p.old_files == ["HFoC_Group_Model - Transportation.xlsm"]

    assert discovery.plan_l2(root, s, codes, codes=["TJED"], name="").action == "no name"
    assert discovery.plan_l2(root, s, codes, letters=["M"]).action == "no folder"       # no M_ folder
    assert discovery.plan_l2(root, s, codes, letters=["Q"]).action == "no codes"
    assert discovery.plan_l2(root, s, codes, letters=["E", "T"], name="Mixed").action == "no folder"
    s["paths"]["l2_dir"] = "L2 Models"
    p = discovery.plan_l2(root, s, codes, letters=["M"], name="Manufacturing")
    assert p.action == "create" and p.target == root / "L2 Models/HFC_Model - Manufacturing.xlsx"
    assert p.codes == ["MFHE", "MFMF"]
    # a registered group with the same rule keeps its id, name and file
    f = root / "elsewhere/HFC_Model - MF.xlsx"; f.parent.mkdir(); f.write_bytes(b"x")
    reg = [Model("L2_MF", "L2", "MF group", "prefix: m", str(f))]
    p = discovery.plan_l2(root, s, codes, letters=["M"], registered=reg)
    assert (p.model_id, p.name, p.action, p.target) == ("L2_MF", "MF group", "update", f)
