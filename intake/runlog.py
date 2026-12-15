"""Intake run log: always a local run.json in the run folder; also HFC_DATA.INTAKE.LOAD_* when it can.
Never raises: a failed log write is reported, never fails the load."""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path

from .settings import LOG_TABLES_SQL, RUNS_DIR, intake_settings


def _plain(v):
    if v is None:
        return None
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):       # numpy scalar
        v = v.item()
    if isinstance(v, float) and math.isnan(v):
        return None
    try:
        import pandas as pd
        if v is pd.NaT or (isinstance(v, pd.Timestamp) and pd.isna(v)):
            return None
        if isinstance(v, pd.Timestamp):
            return v.to_pydatetime()
    except Exception:
        pass
    return v


def _insert(cur, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    cols = list(rows[0])
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)})"
    cur.executemany(sql, [tuple(_plain(r.get(c)) for c in cols) for r in rows])


def write_remote(src, settings: dict, run: dict, tables: list[dict], errors: list[dict], parity: list[dict]) -> str | None:
    """Append the run to INTAKE.LOAD_*; creates the tables on first use. Returns an error message or None."""
    i = intake_settings(settings)
    schema = f'{i["database"]}.{i["log_schema"]}'
    try:
        cur = src.conn.cursor()
        try:
            for body in ddl_statements(schema):
                cur.execute(body)
            rid = run["RUN_ID"]
            _insert(cur, f"{schema}.LOAD_RUN", [run])
            _insert(cur, f"{schema}.LOAD_TABLE", [{"RUN_ID": rid, **t} for t in tables])
            _insert(cur, f"{schema}.LOAD_ERROR", [{"RUN_ID": rid, **e} for e in errors])
            _insert(cur, f"{schema}.LOAD_PARITY", [{"RUN_ID": rid, **{k: p.get(k) for k in (
                "TABLE_NAME", "COMPARED_WITH", "STATUS", "APP_ROWS", "OLD_ROWS", "ONLY_IN_APP", "ONLY_IN_OLD",
                "L3_DIFFS", "OLD_LOADED_AT", "NOTE")}} for p in parity])
        finally:
            cur.close()
        return None
    except Exception as e:  # noqa: BLE001
        return " ".join(str(e).split())[:500]


def ddl_statements(schema: str) -> list[str]:
    """The log DDL as single statements. Comment lines go first: a ';' inside a comment must not split."""
    text = LOG_TABLES_SQL.read_text(encoding="utf-8").replace("{schema}", schema)
    text = "\n".join(l for l in text.splitlines() if not l.strip().startswith("--"))
    return [b.strip() for b in text.split(";") if b.strip()]


def resend_pending(src, settings: dict, log=print, runs_dir: Path = RUNS_DIR) -> int:
    """Write earlier Snowflake runs whose log write failed (logged on this PC only). Returns how many."""
    n = 0
    if not runs_dir.exists():
        return 0
    for d in sorted(p for p in runs_dir.iterdir() if p.is_dir()):
        path = d / "run.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        s = data.get("summary") or {}
        run = s.get("run") or {}
        if not run or s.get("remote_logged") or str(run.get("TARGET", "")).startswith("("):
            continue                                    # parquet-only runs never go to Snowflake
        err = write_remote(src, settings, run, s.get("tables") or [], s.get("errors") or [], s.get("parity") or [])
        if err:
            log(f"Earlier run {run.get('RUN_ID')} still not logged in Snowflake: {err}")
            return n
        s["remote_logged"] = True
        data["summary"] = s
        path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        log(f"Logged earlier run {run.get('RUN_ID')} to Snowflake")
        n += 1
    return n


def write_local(out_dir: Path, summary: dict) -> None:
    path = Path(out_dir) / "run.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except Exception:
        data = {}
    data["summary"] = summary
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def read_remote(src, settings: dict, limit: int = 50):
    i = intake_settings(settings)
    return src.query(f'SELECT * FROM {i["database"]}.{i["log_schema"]}.LOAD_RUN ORDER BY STARTED_AT DESC LIMIT {int(limit)}')


def read_local(limit: int = 50, runs_dir: Path = RUNS_DIR) -> list[dict]:
    out = []
    if runs_dir.exists():
        for d in sorted((d for d in runs_dir.iterdir() if d.is_dir()), reverse=True)[:limit]:
            try:
                s = json.loads((d / "run.json").read_text(encoding="utf-8")).get("summary")
                if s:
                    out.append(s["run"])
            except Exception:
                continue
    return out


def as_jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v
