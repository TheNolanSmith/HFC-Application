"""Intake: source catalog, extract SQL, extract runner (real .xlsx through DuckDB), push guards and order."""
import hashlib
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # repo root -> intake package

from intake.extract import ExtractResult, duckdb_connection, extract  # noqa: E402
from intake.push import PushRefused, check_login, check_target, push  # noqa: E402
from intake.settings import Source, extract_sql, intake_settings, load_sources  # noqa: E402

# The 15 tables hfc_dbt's 01_* scripts write (05 BANK_ACCOUNTS / 06 ONBOARDING_TASKS deliberately out of scope).
OLD_LOADER_TABLES = {"REF_KEY", "HCRE_REF_KEY", "HCRE_PROP_KEY", "LEGAL_ENTITY", "COMPANY", "INDUSTRY",
                     "FISCAL_YEAR_END", "CLOSING_DATA", "SECTOR",
                     "OWNERSHIP_STRUCTURE", "FULL_ACCOUNT_MAPPING_KEY", "HCRE_TRIAL_BALANCE", "HCRE_ADJUSTMENTS",
                     "TRIAL_BALANCE", "ADJUSTMENTS"}
KNOWN_PARAMS = {"file", "run_id", "run_ts"}


# --------------------------------------------------------------------------- catalog + SQL
def test_catalog_covers_old_loader_exactly():
    tables = [t for s in load_sources().values() for t in s.tables]
    assert set(tables) == OLD_LOADER_TABLES
    assert len(tables) == len(set(tables)), "a table belongs to one source only"


@pytest.mark.parametrize("table", sorted(OLD_LOADER_TABLES))
def test_extract_sql_files(table):
    s = extract_sql(table)
    assert s.ddl.upper().startswith(("CREATE OR REPLACE TABLE", "--")) and f"TABLE {table} (" in s.ddl
    assert s.insert.upper().startswith("INSERT INTO " + table)
    assert set(s.params) <= KNOWN_PARAMS and "file" in s.params
    assert "HASH_KEY" in s.insert or "MD5(" in s.insert


def test_settings_defaults_and_identifiers():
    i = intake_settings({})
    assert (i["target_schema"], i["compare_schema"], i["allow_landing_writes"]) == ("LANDING_APP", "LANDING", False)
    with pytest.raises(ValueError):
        intake_settings({"intake": {"target_schema": "LANDING; DROP TABLE X"}})


def test_target_guard():
    assert check_target(intake_settings({})) == "HFC_DATA.LANDING_APP"
    with pytest.raises(PushRefused):
        check_target(intake_settings({"intake": {"target_schema": "landing"}}))
    assert check_target(intake_settings({"intake": {"target_schema": "LANDING", "allow_landing_writes": True}})) \
        == "HFC_DATA.LANDING"


# --------------------------------------------------------------------------- extract (real xlsx)
@pytest.fixture(scope="module")
def duck():
    try:
        con = duckdb_connection()
    except Exception as e:  # pragma: no cover - no excel extension on this machine
        pytest.skip(f"DuckDB excel extension not available: {e}")
    yield con
    con.close()


def _cleaning_file(path: Path, code: str, bad: bool = False):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Ref Key"
    ws.append(["L3", "L4", "PortCo Account Number", "PortCo Account Description", "HFOC ML"])
    ws.append([code, "0001", " 1000 ", "Cash", 110])
    tb = wb.create_sheet("TB" if not bad else "Not TB")
    tb.append(["L3", "L4", "PortCo Account Number", "PortCo Account Description", "Date", "Perpetual"])
    tb.append([code, "0001", " 1000 ", "Cash", 46022, 1234.567])
    tb.append([code, "0001", "4000", "Revenue", 46022, -50])
    adj = wb.create_sheet("Adj. TB")
    adj.append(["L3", "L4", "PortCo Account Number", "PortCo Account Description", "Date", "Periodic"])
    adj.append([code, "0001", "1000", "Cash", 46022, 5])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


CAT = {"cleaning_files": Source("cleaning_files", "L4 cleaning files", "Cleaning Files/*.xlsx",
                                ("REF_KEY", "TRIAL_BALANCE", "ADJUSTMENTS"))}


def _run(tmp_path, duck, **kw):
    return extract({}, ["cleaning_files"], catalog=CAT, root=tmp_path / "root", runs_dir=tmp_path / "runs",
                   con=duck, log=lambda m: None, **kw)


def test_extract_cleaning_files(tmp_path, duck):
    import duckdb

    cf = tmp_path / "root" / "Cleaning Files"
    _cleaning_file(cf / "BLIN_TB.xlsx", "BLIN")
    _cleaning_file(cf / "DOBW_TB.xlsx", "DOBW")
    (cf / "~$BLIN_TB.xlsx").write_bytes(b"lock")                 # Excel lock file: skipped
    res = _run(tmp_path, duck)
    sr = res.sources[0]
    assert sr.status == "ok" and sr.files_ok == 2 and sr.files_failed == 0
    assert res.rows == {"REF_KEY": 2, "TRIAL_BALANCE": 4, "ADJUSTMENTS": 2}
    row = duckdb.sql(f"SELECT L3, PORTCO_ACCOUNT_NUMBER, PERIOD_END_DATE, PERPETUAL_YTD, HASH_KEY "
                     f"FROM '{res.parquet['TRIAL_BALANCE'].as_posix()}' WHERE L3 = 'BLIN' "
                     f"ORDER BY PORTCO_ACCOUNT_NUMBER LIMIT 1").fetchone()
    assert row[:3] == ("BLIN", "1000", date(2025, 12, 31))
    assert float(row[3]) == 1234.57
    assert row[4] == hashlib.md5("BLIN|0001|1000|2025-12-31".encode()).hexdigest()
    assert (res.out_dir / "run.json").exists()


def test_bad_file_blocks_source_unless_partial(tmp_path, duck):
    cf = tmp_path / "root" / "Cleaning Files"
    _cleaning_file(cf / "BLIN_TB.xlsx", "BLIN")
    _cleaning_file(cf / "ZZZZ_TB.xlsx", "ZZZZ", bad=True)       # no 'TB' sheet
    res = _run(tmp_path, duck)
    assert res.sources[0].status == "failed" and res.parquet == {}
    assert res.errors() and "ZZZZ" in res.errors()[0]["FILE_PATH"]
    res = _run(tmp_path, duck, allow_partial=True)
    assert res.sources[0].status == "partial" and res.rows["TRIAL_BALANCE"] == 2


def test_missing_required_source(tmp_path, duck):
    res = _run(tmp_path, duck)
    assert res.sources[0].status == "failed" and "No files match" in res.sources[0].message


# --------------------------------------------------------------------------- push (fake Snowflake)
class _Cur:
    def __init__(self, log, rows_loaded, existing):
        self.log, self.rows_loaded, self.existing = log, rows_loaded, existing
        self.description, self._rows = None, []

    def execute(self, sql, params=None):
        q = " ".join(sql.split())
        self.log.append(q)
        self.description, self._rows = None, []
        if q.startswith("SHOW TABLES"):
            t = q.split("'")[1]
            self._rows = [(t,)] if t in self.existing else []
        elif q.startswith("COPY INTO"):
            t = q.split()[2].split(".")[-1]
            self.description = [("file",), ("status",), ("rows_parsed",), ("rows_loaded",)]
            self._rows = [("f", "LOADED", self.rows_loaded[t], self.rows_loaded[t])]

    def fetchall(self):
        return self._rows

    def close(self):
        pass


class _Src:
    def __init__(self, rows_loaded, existing=()):
        self.sql, self.rows_loaded, self.existing = [], rows_loaded, set(existing)

    @property
    def conn(self):
        src = self

        class C:
            def cursor(self):
                return _Cur(src.sql, src.rows_loaded, src.existing)
        return C()

    def whoami(self):
        return {"U": "SVC_INTAKE", "R": "SVC_INTAKE_ROLE", "W": "HFC_WH_INTAKE"}


def _extracted(tmp_path, rows):
    ex = ExtractResult("run-1", datetime.now(timezone.utc), tmp_path)
    for t, n in rows.items():
        p = tmp_path / f"{t}.parquet"
        p.write_bytes(b"x")
        ex.parquet[t], ex.rows[t] = p, n
    return ex


def test_push_order_and_shadow_create(tmp_path):
    src = _Src({"REF_KEY": 2, "TRIAL_BALANCE": 4}, existing={"REF_KEY"})
    loaded = push(src, _extracted(tmp_path, {"REF_KEY": 2, "TRIAL_BALANCE": 4}), {}, log=lambda m: None)
    assert loaded == {"REF_KEY": 2, "TRIAL_BALANCE": 4}
    kinds = [q.split()[0] for q in src.sql]
    assert kinds == ["CREATE", "SHOW", "SHOW", "CREATE", "PUT", "PUT", "BEGIN", "DELETE", "COPY", "DELETE", "COPY",
                     "COMMIT", "REMOVE"]
    assert "CREATE TABLE HFC_DATA.LANDING_APP.TRIAL_BALANCE LIKE HFC_DATA.LANDING.TRIAL_BALANCE" in src.sql
    assert not any("HFC_DATA.LANDING." in q and q.startswith(("DELETE", "COPY")) for q in src.sql)


def test_push_rolls_back_on_row_mismatch(tmp_path):
    src = _Src({"REF_KEY": 1}, existing={"REF_KEY"})
    with pytest.raises(RuntimeError, match="loaded 1 rows, extracted 2"):
        push(src, _extracted(tmp_path, {"REF_KEY": 2}), {}, log=lambda m: None)
    assert "ROLLBACK" in src.sql and "COMMIT" not in src.sql and src.sql[-1].startswith("REMOVE")


def test_push_refuses_landing_and_wrong_login(tmp_path):
    with pytest.raises(PushRefused):
        push(_Src({}), _extracted(tmp_path, {"REF_KEY": 1}), {"intake": {"target_schema": "LANDING"}})
    with pytest.raises(PushRefused):
        check_login(_Src({}), {"user": "SVC_MODELS_REFRESH", "role": "SVC_MODELS_REFRESH_ROLE"})
    assert check_login(_Src({}), {"user": "svc_intake", "role": "SVC_INTAKE_ROLE"})["U"] == "SVC_INTAKE"


# --------------------------------------------------------------------------- compare with hfc_dbt parquet
def test_compare_parquet(tmp_path):
    import duckdb

    from intake.parity_local import compare_parquet

    old_dir, new_dir = tmp_path / "old", tmp_path / "new"
    old_dir.mkdir(), new_dir.mkdir()
    base = "SELECT * FROM (VALUES ('BLIN','1000',1.0,'a','r1'), ('BLIN','4000',2.0,'a','r1'), ('DOBW','1000',3.0,'a','r1'))" \
           " t(L3, PORTCO_ACCOUNT_NUMBER, AMT, SOURCE, RUN_ID)"
    duckdb.sql(f"COPY ({base}) TO '{(old_dir / 'TB.parquet').as_posix()}' (FORMAT PARQUET)")
    # same data, different audit columns -> match
    duckdb.sql(f"COPY (SELECT * REPLACE ('b' AS SOURCE, 'r2' AS RUN_ID) FROM ({base})) "
               f"TO '{(new_dir / 'TB.parquet').as_posix()}' (FORMAT PARQUET)")
    # one DOBW amount changed -> different, DOBW named
    duckdb.sql(f"COPY (SELECT * REPLACE (CASE WHEN L3 = 'DOBW' THEN 9.0 ELSE AMT END AS AMT) FROM ({base})) "
               f"TO '{(new_dir / 'TB2.parquet').as_posix()}' (FORMAT PARQUET)")
    s = {"paths": {"old_parquet_dir": str(old_dir)}}
    r = compare_parquet({"TB": new_dir / "TB.parquet"}, s, log=lambda m: None)[0]
    assert r["STATUS"] == "MATCH" and r["APP_ROWS"] == r["OLD_ROWS"] == 3
    (old_dir / "TB2.parquet").write_bytes((old_dir / "TB.parquet").read_bytes())
    r = compare_parquet({"TB2": new_dir / "TB2.parquet"}, s, log=lambda m: None)[0]
    assert r["STATUS"] == "DIFFERENT" and r["ONLY_IN_APP"] == r["ONLY_IN_OLD"] == 1 and r["L3_DIFFS"] == "DOBW (1/1)"
    r = compare_parquet({"NOPE": new_dir / "TB.parquet"}, s, log=lambda m: None)[0]
    assert r["STATUS"] == "NO_OLD_FILE"


# --------------------------------------------------------------------------- live mode (LANDING)
def test_live_mode_switch():
    from intake.load import live_mode

    assert not live_mode({})
    assert not live_mode({"intake": {"target_schema": "LANDING"}})            # no cutover switch
    assert live_mode({"intake": {"target_schema": "LANDING", "allow_landing_writes": True}})


def test_compare_in_place_uses_time_travel():
    import pandas as pd

    from intake.parity import compare_table

    seen = []

    class Q:
        def query(self, sql, params=None):
            seen.append(" ".join(sql.split()))
            if "INFORMATION_SCHEMA" in sql:
                return pd.DataFrame({"COLUMN_NAME": ["L3", "AMT", "RUN_ID"]})
            return pd.DataFrame({"N": [5], "H": [123], "LOADED": [None]})

    i = intake_settings({"intake": {"target_schema": "LANDING", "allow_landing_writes": True}})
    r = compare_table(Q(), i, "TRIAL_BALANCE", old_at="2026-12-15 14:40:00.000000000 -0600")
    assert r["STATUS"] == "MATCH" and r["APP_ROWS"] == r["OLD_ROWS"] == 5
    old_q = [q for q in seen if "LOADED" in q][0]
    assert "HFC_DATA.LANDING.TRIAL_BALANCE AT(TIMESTAMP => '2026-12-15 14:40:00.000000000 -0600'::TIMESTAMP_TZ)" in old_q
    assert '"RUN_ID"' not in old_q                                             # audit columns excluded


def test_log_ddl_splits_cleanly():
    from intake.runlog import ddl_statements

    stmts = ddl_statements("HFC_DATA.INTAKE")
    assert len(stmts) == 4 and all(s.startswith("CREATE TABLE IF NOT EXISTS HFC_DATA.INTAKE.LOAD_") for s in stmts)
