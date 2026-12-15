"""Compare the app's parquet with the parquet the old hfc_dbt pipeline writes (no Snowflake).

Old files: paths.old_parquet_dir (default the shared 'Parquet Data Files' folder). Read only.
Per table: row count, then rows only on each side (EXCEPT ALL both ways, so duplicates count),
ignoring SOURCE / RUN_ID / RUN_TIMESTAMP, and the L3 codes that differ. A difference is only
meaningful if both read the same Excel: run hfc_dbt's 01_* scripts and the app back to back
(OLD_LOADED_AT shows when the old parquet was written).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

from core.config import expand_path

from .settings import sharepoint_root

Log = Callable[[str], None]
AUDIT_COLS = {"SOURCE", "RUN_ID", "RUN_TIMESTAMP"}
DEFAULT_OLD_DIR = "Global CF - Documents/Data Governance/The Good Stuff/Snowflake/Parquet Data Files"


def old_parquet_dir(settings: dict) -> Path:
    custom = (settings.get("paths") or {}).get("old_parquet_dir")
    return expand_path(custom) if custom else sharepoint_root(settings) / DEFAULT_OLD_DIR


def _lit(p: Path) -> str:
    return p.as_posix().replace("'", "''")


def _q(c: str) -> str:
    return '"' + c.replace('"', '""') + '"'


def compare_table(con, table: str, new: Path, old: Path) -> dict:
    out = {"TABLE_NAME": table, "COMPARED_WITH": str(old), "STATUS": "", "APP_ROWS": None, "OLD_ROWS": None,
           "ONLY_IN_APP": None, "ONLY_IN_OLD": None, "L3_DIFFS": "", "OLD_LOADED_AT": None, "NOTE": ""}
    if not old.exists():
        out.update(STATUS="NO_OLD_FILE", NOTE=f"{old.name} not in the old parquet folder")
        return out
    out["OLD_LOADED_AT"] = datetime.fromtimestamp(old.stat().st_mtime).replace(microsecond=0)
    n, o = f"read_parquet('{_lit(new)}')", f"read_parquet('{_lit(old)}')"
    old_cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {o}").fetchall()]
    new_cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {n}").fetchall()}
    cols = [c for c in old_cols if c.upper() not in AUDIT_COLS and c in new_cols]
    missing = [c for c in old_cols if c.upper() not in AUDIT_COLS and c not in new_cols]
    cl = ", ".join(_q(c) for c in cols)
    out["APP_ROWS"] = con.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0]
    out["OLD_ROWS"] = con.execute(f"SELECT COUNT(*) FROM {o}").fetchone()[0]
    a_only = f"(SELECT {cl} FROM {n} EXCEPT ALL SELECT {cl} FROM {o})"
    o_only = f"(SELECT {cl} FROM {o} EXCEPT ALL SELECT {cl} FROM {n})"
    out["ONLY_IN_APP"] = con.execute(f"SELECT COUNT(*) FROM {a_only}").fetchone()[0]
    out["ONLY_IN_OLD"] = con.execute(f"SELECT COUNT(*) FROM {o_only}").fetchone()[0]
    if missing:
        out["NOTE"] = f"columns missing in app parquet: {', '.join(missing)}"
    if out["ONLY_IN_APP"] == 0 and out["ONLY_IN_OLD"] == 0 and not missing:
        out["STATUS"] = "MATCH"
        return out
    out["STATUS"] = "DIFFERENT"
    if "L3" in cols:
        rows = con.execute(f"""
            SELECT COALESCE(L3, '(blank)') AS L3, COUNT(*) FILTER (WHERE side = 'A') AS a,
                   COUNT(*) FILTER (WHERE side = 'O') AS o
            FROM (SELECT 'A' AS side, L3 FROM {a_only} UNION ALL SELECT 'O', L3 FROM {o_only})
            GROUP BY 1 ORDER BY a + o DESC LIMIT 25""").fetchall()
        out["L3_DIFFS"] = ", ".join(f"{l3} ({a}/{b})" for l3, a, b in rows)
    return out


def compare_parquet(new_files: dict[str, Path], settings: dict, log: Log = print) -> list[dict]:
    import duckdb

    old_dir = old_parquet_dir(settings)
    log(f"Comparing with hfc_dbt parquet in {old_dir}")
    con = duckdb.connect()
    results = []
    try:
        for t, p in new_files.items():
            try:
                r = compare_table(con, t, Path(p), old_dir / f"{t}.parquet")
            except Exception as e:  # noqa: BLE001 - one table never stops the others
                r = {"TABLE_NAME": t, "STATUS": "ERROR", "NOTE": str(e).splitlines()[0][:300]}
            results.append(r)
            log(format_result(r))
    finally:
        con.close()
    return results


def format_result(r: dict) -> str:
    t = r["TABLE_NAME"]
    if r["STATUS"] == "MATCH":
        return f"  = {t}: match ({r['APP_ROWS']:,} rows)"
    if r["STATUS"] == "DIFFERENT":
        return (f"  ≠ {t}: app {r['APP_ROWS']:,} vs old {r['OLD_ROWS']:,} rows; {r['ONLY_IN_APP']:,} only in app, "
                f"{r['ONLY_IN_OLD']:,} only in old" + (f" · L3 (app/old): {r['L3_DIFFS']}" if r.get("L3_DIFFS") else "")
                + (f" · {r['NOTE']}" if r.get("NOTE") else ""))
    return f"  ? {t}: {r['STATUS']} {r.get('NOTE', '')}"
