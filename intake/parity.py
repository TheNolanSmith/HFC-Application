"""Step 3 (shadow mode): compare what intake loaded with HFC_DATA.LANDING (loaded by hfc_dbt).

Per table: row count and HASH_AGG over every column except SOURCE / RUN_ID / RUN_TIMESTAMP.
Equal -> MATCH. Otherwise rows only on one side (MINUS both ways) and, when the table has L3,
the L3 codes that differ. A difference is only meaningful if both loads read the same Excel:
run the old pipeline and intake back to back (LANDING's load time is shown for that reason).
"""
from __future__ import annotations

from typing import Callable

from .parity_local import format_result
from .settings import intake_settings

Log = Callable[[str], None]
AUDIT_COLS = {"SOURCE", "RUN_ID", "RUN_TIMESTAMP"}


def _columns(src, db: str, schema: str, table: str) -> list[str]:
    df = src.query(
        f"SELECT COLUMN_NAME FROM {db}.INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA = %(s)s AND TABLE_NAME = %(t)s ORDER BY ORDINAL_POSITION",
        {"s": schema, "t": table},
    )
    return [str(c) for c in df.iloc[:, 0]] if not df.empty else []


def _q(c: str) -> str:
    return '"' + c.replace('"', '""') + '"'


def compare_table(src, isettings: dict, table: str, old_at: str | None = None) -> dict:
    """App's table vs the old copy. old_at (a TIMESTAMP_TZ string) compares the target with ITSELF as it was
    at that moment (Time Travel): used when intake loads LANDING directly, to prove the push changed nothing."""
    db, new_s, old_s = isettings["database"], isettings["target_schema"], isettings["compare_schema"]
    new, old = f"{db}.{new_s}.{table}", f"{db}.{old_s}.{table}"
    if old_at:
        old = f"{old} AT(TIMESTAMP => '{old_at}'::TIMESTAMP_TZ)"
    out = {"TABLE_NAME": table, "COMPARED_WITH": old, "STATUS": "", "APP_ROWS": None, "OLD_ROWS": None, "ONLY_IN_APP": None,
           "ONLY_IN_OLD": None, "L3_DIFFS": "", "OLD_LOADED_AT": None, "NOTE": ""}
    old_cols = _columns(src, db, old_s, table)
    if not old_cols:
        out.update(STATUS="NO_LANDING_TABLE", NOTE=f"{old} not found")
        return out
    new_cols = set(_columns(src, db, new_s, table))
    cols = [c for c in old_cols if c not in AUDIT_COLS and c in new_cols]
    missing = [c for c in old_cols if c not in AUDIT_COLS and c not in new_cols]
    cl = ", ".join(_q(c) for c in cols)
    loaded = "MAX(RUN_TIMESTAMP)" if "RUN_TIMESTAMP" in old_cols else "NULL"
    a = src.query(f"SELECT COUNT(*) AS N, HASH_AGG({cl}) AS H FROM {new}").iloc[0]
    b = src.query(f"SELECT COUNT(*) AS N, HASH_AGG({cl}) AS H, {loaded} AS LOADED FROM {old}").iloc[0]
    out.update(APP_ROWS=int(a["N"]), OLD_ROWS=int(b["N"]), OLD_LOADED_AT=b["LOADED"])
    if missing:
        out["NOTE"] = f"columns not in {new_s}: {', '.join(missing)}"
    if out["APP_ROWS"] == out["OLD_ROWS"] and str(a["H"]) == str(b["H"]) and not missing:
        out.update(STATUS="MATCH", ONLY_IN_APP=0, ONLY_IN_OLD=0)
        return out

    d = src.query(f"""
        WITH n AS (SELECT {cl} FROM {new}), o AS (SELECT {cl} FROM {old})
        SELECT (SELECT COUNT(*) FROM (SELECT * FROM n MINUS SELECT * FROM o)) AS ONLY_NEW,
               (SELECT COUNT(*) FROM (SELECT * FROM o MINUS SELECT * FROM n)) AS ONLY_OLD""").iloc[0]
    out.update(STATUS="DIFFERENT", ONLY_IN_APP=int(d["ONLY_NEW"]), ONLY_IN_OLD=int(d["ONLY_OLD"]))
    if out["ONLY_IN_APP"] == 0 and out["ONLY_IN_OLD"] == 0:
        out["NOTE"] = (out["NOTE"] + "; " if out["NOTE"] else "") + "same distinct rows, different duplicate counts"
    if "L3" in cols:
        l3 = src.query(f"""
            WITH n AS (SELECT {cl} FROM {new}), o AS (SELECT {cl} FROM {old}),
                 x AS (SELECT 'APP' AS SIDE, L3 FROM (SELECT * FROM n MINUS SELECT * FROM o)
                       UNION ALL SELECT 'LANDING', L3 FROM (SELECT * FROM o MINUS SELECT * FROM n))
            SELECT COALESCE(L3, '(blank)') AS L3, COUNT_IF(SIDE = 'APP') AS A, COUNT_IF(SIDE = 'LANDING') AS L
            FROM x GROUP BY 1 ORDER BY A + L DESC LIMIT 25""")
        out["L3_DIFFS"] = ", ".join(f"{r.L3} ({int(r.A)}/{int(r.L)})" for r in l3.itertuples(index=False))
    return out


def snowflake_now(src) -> str:
    """Server time, for a Time Travel comparison of the target before vs after the push."""
    return str(src.query("SELECT TO_VARCHAR(CURRENT_TIMESTAMP(), 'YYYY-MM-DD HH24:MI:SS.FF9 TZHTZM') AS T").iloc[0, 0])


def compare(src, tables: list[str], settings: dict, log: Log = print, old_at: str | None = None) -> list[dict]:
    isettings = intake_settings(settings)
    results = []
    for t in tables:
        try:
            r = compare_table(src, isettings, t, old_at)
        except Exception as e:  # noqa: BLE001 - one table's check never stops the others
            r = {"TABLE_NAME": t, "STATUS": "ERROR", "NOTE": str(e).splitlines()[0][:300]}
        results.append(r)
        log(format_result(r))
    return results
