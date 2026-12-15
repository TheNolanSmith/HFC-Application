"""Intake settings, the source catalog (config/intake_sources.yaml) and the extract SQL files."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from core.config import CONFIG_DIR, DATA_DIR, SQL_DIR, expand_path

SOURCES_FILE = CONFIG_DIR / "intake_sources.yaml"
EXTRACT_SQL_DIR = SQL_DIR / "intake" / "extract"
LOG_TABLES_SQL = SQL_DIR / "intake" / "load_log_tables.sql"
RUNS_DIR = DATA_DIR / "intake" / "runs"

DEFAULTS = {
    "database": "HFC_DATA",
    "target_schema": "LANDING_APP",     # shadow schema while hfc_dbt still loads LANDING
    "compare_schema": "LANDING",        # what the parity check compares against
    "allow_landing_writes": False,      # cutover switch: the only way intake may write LANDING
    "log_schema": "INTAKE",             # LOAD_RUN / LOAD_TABLE / LOAD_ERROR / LOAD_PARITY
    "stage": "STG_INTAKE",              # intake's own internal stage in the target schema
    "keep_runs": 5,                     # local run folders (parquet + run.json) kept under data/intake/runs
}
PROTECTED_SCHEMA = "LANDING"            # the schema the old pipeline and dbt read today
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,254}$")


def intake_settings(settings: dict) -> dict:
    out = {**DEFAULTS, **(settings.get("intake") or {})}
    for k in ("database", "target_schema", "compare_schema", "log_schema", "stage"):
        v = str(out[k] or "").strip().upper()
        if not _IDENT.match(v):
            raise ValueError(f"intake.{k} must be a plain Snowflake identifier, got {out[k]!r}")
        out[k] = v
    return out


def sharepoint_root(settings: dict) -> Path:
    return expand_path((settings.get("paths") or {}).get("sharepoint_root") or "~/DHR Global")


@dataclass(frozen=True)
class Source:
    name: str
    label: str
    files: str
    tables: tuple[str, ...]
    required: bool = True

    def find_files(self, root: Path) -> list[Path]:
        """Matching files, sorted; Excel lock files (~$...) skipped."""
        return sorted(p for p in Path(root).glob(self.files) if p.is_file() and not p.name.startswith("~$"))


def load_sources(path: Path | None = None) -> dict[str, Source]:
    with open(path or SOURCES_FILE, encoding="utf-8") as f:
        raw = (yaml.safe_load(f) or {}).get("sources") or {}
    out = {}
    for name, c in raw.items():
        tables = tuple(str(t).upper() for t in c.get("tables") or [])
        if not tables or not c.get("files"):
            raise ValueError(f"intake source '{name}' needs files and tables")
        out[name] = Source(name, c.get("label") or name, str(c["files"]), tables, bool(c.get("required", True)))
    return out


@dataclass(frozen=True)
class ExtractSql:
    table: str
    ddl: str
    insert: str
    params: tuple[str, ...] = field(default=())


_PARAM = re.compile(r"\$([a-z_]+)\b")


def extract_sql(table: str, sql_dir: Path | None = None) -> ExtractSql:
    path = Path(sql_dir or EXTRACT_SQL_DIR) / f"{table}.sql"
    if not path.exists():
        raise FileNotFoundError(f"No extract SQL for {table}: {path}")
    text = path.read_text(encoding="utf-8")
    if "-- @insert" not in text:
        raise ValueError(f"{path.name}: missing the '-- @insert' line between the DDL and the INSERT")
    ddl, insert = text.split("-- @insert", 1)
    # parameters used by the INSERT (comments stripped so '$' in a comment can't count)
    body = "\n".join(l.split("--", 1)[0] for l in insert.splitlines())
    return ExtractSql(table, ddl.strip(), insert.strip(), tuple(sorted(set(_PARAM.findall(body)))))
