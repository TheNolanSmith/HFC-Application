"""Run the intake load: Excel -> parquet, compared with the old hfc_dbt parquet; optionally pushed to Snowflake.

Default (proving phase): extract to the app's own run folder and compare every table with the parquet
hfc_dbt writes to the shared 'Parquet Data Files' folder. No Snowflake at all.
--push loads intake.target_schema (shadow LANDING_APP by default; needs sql/admin/setup_intake_landing_app.sql)
and compares it with LANDING in Snowflake instead.

From the app: Data intake page. From PowerShell (repo root, venv active):
    python -m intake.load                       # all sources -> parquet, compare with hfc_dbt parquet
    python -m intake.load --list                # sources and how many files each finds
    python -m intake.load cleaning_files entities
    python -m intake.load --push                # also load Snowflake (shadow) and compare there
    python -m intake.load --allow-partial       # load a source even if some of its files failed
Exit code 0 = everything requested extracted/loaded (and matched, when compared), 1 = anything else.
"""
from __future__ import annotations

import argparse
import getpass
import socket
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from core.config import load_settings          # intake/__init__ put app/ on sys.path
from core.sources import SnowflakeSource

from .extract import ExtractResult, extract
from .parity import compare
from .parity_local import compare_parquet
from .push import PushRefused, check_login, check_target, push
from .runlog import write_local, write_remote
from .settings import intake_settings, load_sources, sharepoint_root

Log = Callable[[str], None]


@dataclass
class IntakeRun:
    extracted: ExtractResult
    status: str                                     # SUCCESS | PARTIAL | FAILED
    target: str = ""                                # schema, or "(parquet only)"
    loaded: dict[str, int] = field(default_factory=dict)
    parity: list[dict] = field(default_factory=list)
    message: str = ""
    log_error: str | None = None
    seconds: float = 0.0

    @property
    def parity_summary(self) -> str:
        if not self.parity:
            return ""
        n = {}
        for p in self.parity:
            n[p["STATUS"]] = n.get(p["STATUS"], 0) + 1
        return ", ".join(f"{v} {k.lower().replace('_', ' ')}" for k, v in sorted(n.items()))

    @property
    def all_match(self) -> bool:
        return bool(self.parity) and all(p["STATUS"] == "MATCH" for p in self.parity)


def intake_connection(settings: dict) -> tuple[SnowflakeSource, dict]:
    cfg = (settings.get("connections") or {}).get("intake")
    if not cfg:
        raise PushRefused("No connections.intake in settings.yaml. Run: python scripts\\service_login.py activate SVC_INTAKE")
    return SnowflakeSource(cfg), cfg


def run_intake(settings: dict, sources: list[str] | None = None, *, do_push: bool = False, do_compare: bool = True,
               allow_partial: bool = False, log: Log = print, src: SnowflakeSource | None = None) -> IntakeRun:
    t0 = time.time()
    started = datetime.now(timezone.utc)
    isettings = intake_settings(settings)
    own_src = False
    if do_push:
        check_target(isettings)                     # refuse LANDING before reading a single file
        if src is None:
            src, cfg = intake_connection(settings)
            own_src = True
        else:
            cfg = (settings.get("connections") or {}).get("intake") or {}
        who = check_login(src, cfg)
        log(f"Snowflake: {who['U']} / {who['R']} / {who['W']} → {isettings['database']}.{isettings['target_schema']}")

    try:
        ex = extract(settings, sources, allow_partial=allow_partial, log=log)
        srcs = ex.sources
        failed = [s for s in srcs if s.status == "failed"]
        run = IntakeRun(ex, "FAILED", target="(parquet only)")
        if do_push and ex.parquet:
            run.target = check_target(isettings)
            try:
                run.loaded = push(src, ex, settings, log=log)
            except Exception as e:  # noqa: BLE001
                run.message = f"Push failed, nothing changed in {run.target}: {e}"
                log(run.message)
        done = run.loaded if do_push else ex.rows
        if do_compare and done:
            if do_push and isettings["target_schema"] != isettings["compare_schema"]:
                log(f"Comparing with {isettings['database']}.{isettings['compare_schema']}…")
                run.parity = compare(src, list(done), settings, log=log)
            elif not do_push:
                run.parity = compare_parquet({t: ex.parquet[t] for t in done}, settings, log=log)
        if done and not run.message:
            run.status = "PARTIAL" if failed or any(s.status == "partial" for s in srcs) else "SUCCESS"
        bits = [run.message] if run.message else []
        if failed:
            bits.append(f"not loaded: {', '.join(s.name for s in failed)}")
        if run.parity:
            bits.append(f"compare: {run.parity_summary}")
        run.message = "; ".join(bits)
        run.seconds = round(time.time() - t0, 1)

        table_rows = [{"TABLE_NAME": t, "SOURCE_NAME": s.name, "ROWS_EXTRACTED": ex.rows.get(t),
                       "ROWS_LOADED": run.loaded.get(t) if do_push else None,
                       "STATUS": "LOADED" if t in done else "NOT_LOADED", "MESSAGE": s.message}
                      for s in srcs for t in s.tables]
        run_row = {
            "RUN_ID": ex.run_id, "STARTED_AT": started, "FINISHED_AT": datetime.now(timezone.utc),
            "USER_NAME": getpass.getuser(), "HOST": socket.gethostname(), "TARGET": run.target,
            "SOURCES": ",".join(s.name for s in srcs), "STATUS": run.status,
            "FILES_OK": sum(s.files_ok for s in srcs), "FILES_FAILED": sum(s.files_failed for s in srcs),
            "TABLES_PUSHED": len(done), "ROWS_PUSHED": sum(done.values()),
            "PARITY": run.parity_summary, "SECONDS": run.seconds, "MESSAGE": run.message[:2000],
        }
        write_local(ex.out_dir, {"run": run_row, "tables": table_rows, "errors": ex.errors(), "parity": run.parity})
        if do_push and src is not None:
            run.log_error = write_remote(src, settings, run_row, table_rows, ex.errors(), run.parity)
            if run.log_error:
                log(f"Logged on this PC only — Snowflake log write failed: {run.log_error}")
    finally:
        if own_src:
            src.close()
    log(f"Done: {run.status} in {run.seconds:.0f}s" + (f" · {run.message}" if run.message else ""))
    return run


def _list(settings: dict) -> None:
    root = sharepoint_root(settings)
    print(f"Root: {root}")
    for name, s in load_sources().items():
        n = len(s.find_files(root))
        print(f"  {name:22} {n:4} file(s)  → {', '.join(s.tables)}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m intake.load", description=__doc__.split("\n")[0])
    p.add_argument("sources", nargs="*", help="source names from config/intake_sources.yaml (default: all)")
    p.add_argument("--list", action="store_true", help="list sources and file counts, then stop")
    p.add_argument("--push", action="store_true", help="also load Snowflake (intake.target_schema) and compare there")
    p.add_argument("--no-compare", action="store_true", help="skip the comparison with the old pipeline")
    p.add_argument("--allow-partial", action="store_true", help="load a source even if some of its files failed")
    a = p.parse_args(argv)
    settings = load_settings()
    if a.list:
        _list(settings)
        return 0
    try:
        run = run_intake(settings, a.sources or None, do_push=a.push, do_compare=not a.no_compare,
                         allow_partial=a.allow_partial)
    except PushRefused as e:
        print(f"Refused: {e}")
        return 1
    ok = run.status == "SUCCESS" and (not run.parity or run.all_match)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
