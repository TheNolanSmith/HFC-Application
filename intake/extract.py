"""Step 1: Excel -> parquet, with DuckDB (same SQL as the hfc_dbt 01_* scripts).

Each run writes its own folder, data/intake/runs/<stamp>_<run>/, holding one <TABLE>.parquet per
table plus run.json. Nothing is written to the shared SharePoint 'Parquet Data Files' folder the old
pipeline uses, so the two can run side by side.

Rules (stricter than the old scripts, on purpose):
  - a file's tables load together or not at all (as before);
  - a source whose files didn't all load is not written (so not pushed) unless allow_partial:
    a partial TRIAL_BALANCE would drop that company's rows from LANDING and, via the snapshots,
    from the marts;
  - a table that comes out empty is never written (it would wipe the LANDING table);
  - a required source with no files is an error.
"""
from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .settings import RUNS_DIR, Source, extract_sql, intake_settings, load_sources, sharepoint_root

Log = Callable[[str], None]


@dataclass
class FileResult:
    path: str
    ok: bool
    rows: dict[str, int] = field(default_factory=dict)
    error_type: str = ""
    error: str = ""


@dataclass
class SourceResult:
    name: str
    label: str
    tables: list[str]
    status: str = "pending"          # ok | partial | failed | no_files
    message: str = ""
    files: list[FileResult] = field(default_factory=list)
    rows: dict[str, int] = field(default_factory=dict)

    @property
    def files_ok(self) -> int:
        return sum(f.ok for f in self.files)

    @property
    def files_failed(self) -> int:
        return sum(not f.ok for f in self.files)

    @property
    def written(self) -> bool:
        return self.status in ("ok", "partial")


@dataclass
class ExtractResult:
    run_id: str
    run_ts: datetime
    out_dir: Path
    sources: list[SourceResult] = field(default_factory=list)
    parquet: dict[str, Path] = field(default_factory=dict)     # table -> file, written tables only
    rows: dict[str, int] = field(default_factory=dict)         # table -> rows in the parquet

    def table_source(self) -> dict[str, str]:
        return {t: s.name for s in self.sources for t in s.tables}

    def errors(self) -> list[dict]:
        return [{"SOURCE_NAME": s.name, "FILE_PATH": f.path, "ERROR_TYPE": f.error_type, "ERROR_MESSAGE": f.error}
                for s in self.sources for f in s.files if not f.ok] + \
               [{"SOURCE_NAME": s.name, "FILE_PATH": "", "ERROR_TYPE": "SourceNotLoaded", "ERROR_MESSAGE": s.message}
                for s in self.sources if s.status in ("failed",) and not any(not f.ok for f in s.files)]

    def to_json(self) -> dict:
        return {
            "run_id": self.run_id,
            "run_ts": self.run_ts.isoformat(),
            "out_dir": str(self.out_dir),
            "parquet": {k: str(v) for k, v in self.parquet.items()},
            "rows": self.rows,
            "sources": [asdict(s) for s in self.sources],
        }


def new_run_id() -> str:
    return str(uuid.uuid4())


def duckdb_connection():
    import duckdb

    con = duckdb.connect()
    try:
        con.execute("LOAD excel")
    except Exception:
        con.execute("INSTALL excel")   # first use on this PC (hfc_dbt's venv usually installed it already)
        con.execute("LOAD excel")
    return con


def _file_params(path: Path, run_id: str, run_ts: datetime) -> dict:
    return {"file": str(path), "run_id": run_id, "run_ts": run_ts}


def _sql_literal_path(p: Path) -> str:
    return p.as_posix().replace("'", "''")


def prune_runs(keep: int, runs_dir: Path = RUNS_DIR) -> None:
    if not runs_dir.exists():
        return
    dirs = sorted((d for d in runs_dir.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True)
    for d in dirs[max(int(keep), 1):]:
        shutil.rmtree(d, ignore_errors=True)


def extract(settings: dict, source_names: list[str] | None = None, *, allow_partial: bool = False,
            run_id: str | None = None, log: Log = print, catalog: dict[str, Source] | None = None,
            root: Path | None = None, runs_dir: Path | None = None, sql_dir: Path | None = None,
            con=None) -> ExtractResult:
    """Read the chosen sources (default: all) into parquet. Never raises for a bad file or source;
    the result says what happened. Raises only for setup problems (unknown source, missing SQL)."""
    isettings = intake_settings(settings)
    catalog = catalog or load_sources()
    names = list(source_names or catalog)
    unknown = [n for n in names if n not in catalog]
    if unknown:
        raise ValueError(f"Unknown intake source(s): {', '.join(unknown)} (see config/intake_sources.yaml)")
    sqls = {t: extract_sql(t, sql_dir) for n in names for t in catalog[n].tables}   # fail fast on missing SQL

    run_id = run_id or new_run_id()
    run_ts = datetime.now(timezone.utc)
    root = Path(root) if root else sharepoint_root(settings)
    runs_dir = Path(runs_dir) if runs_dir else RUNS_DIR
    out_dir = runs_dir / f"{run_ts:%Y%m%d-%H%M%S}_{run_id[:8]}"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = ExtractResult(run_id, run_ts, out_dir)
    log(f"Run {run_id} · reading from {root}")

    own_con = con is None
    con = con or duckdb_connection()
    try:
        for name in names:
            src = catalog[name]
            sr = SourceResult(src.name, src.label, list(src.tables))
            res.sources.append(sr)
            files = src.find_files(root)
            if not files:
                sr.status = "failed" if src.required else "no_files"
                sr.message = f"No files match {root / src.files}"
                log(f"{'✖' if src.required else '·'} {src.label}: {sr.message}")
                continue
            log(f"{src.label}: {len(files)} file(s)")
            for t in src.tables:
                con.execute(sqls[t].ddl)
            for path in files:
                fr = FileResult(str(path), ok=False)
                params = _file_params(path, run_id, run_ts)
                try:
                    con.execute("BEGIN TRANSACTION")
                    for t in src.tables:
                        before = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                        s = sqls[t]
                        con.execute(s.insert, {k: params[k] for k in s.params})
                        fr.rows[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] - before
                    con.execute("COMMIT")
                    fr.ok = True
                except Exception as e:  # noqa: BLE001 - one bad file never stops the run
                    try:
                        con.execute("ROLLBACK")
                    except Exception:
                        pass
                    fr.rows = {}
                    fr.error_type, fr.error = type(e).__name__, str(e).strip().splitlines()[0][:500]
                    log(f"  ✖ {path.name}: {fr.error}")
                sr.files.append(fr)

            sr.rows = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in src.tables}
            empty = [t for t, n in sr.rows.items() if n == 0]
            if sr.files_failed and not allow_partial:
                sr.status = "failed"
                sr.message = (f"{sr.files_failed} of {len(files)} file(s) failed; not loaded "
                              "(LANDING_APP keeps its last good copy). Fix the file(s) or allow a partial load.")
            elif empty:
                sr.status = "failed"
                sr.message = f"No rows for {', '.join(empty)}; refusing to load an empty table."
            else:
                sr.status = "partial" if sr.files_failed else "ok"
                sr.message = (f"{sr.files_failed} file(s) skipped (partial load allowed)" if sr.files_failed else "")
                for t in src.tables:
                    out = out_dir / f"{t}.parquet"
                    con.execute(f"COPY {t} TO '{_sql_literal_path(out)}' (FORMAT PARQUET)")
                    res.parquet[t], res.rows[t] = out, sr.rows[t]
            mark = {"ok": "✔", "partial": "◐", "failed": "✖"}.get(sr.status, "·")
            rows = ", ".join(f"{t} {n:,}" for t, n in sr.rows.items())
            log(f"{mark} {src.label}: {sr.files_ok}/{len(files)} files · {rows}" + (f" · {sr.message}" if sr.message else ""))
    finally:
        if own_con:
            con.close()

    (out_dir / "run.json").write_text(json.dumps(res.to_json(), indent=2, default=str), encoding="utf-8")
    prune_runs(isettings["keep_runs"], runs_dir)
    return res
