"""Step 2: parquet -> Snowflake, as SVC_INTAKE.

Target is intake.target_schema (default HFC_DATA.LANDING_APP, the shadow schema). HFC_DATA.LANDING,
which the hfc_dbt loader and dbt use today, is refused unless intake.allow_landing_writes is true.

Per run:
  1. (shadow only) create any missing table LIKE its HFC_DATA.LANDING twin, so column names and
     types match exactly; create intake's own stage;
  2. PUT every parquet to @<stage>/<run_id>/;
  3. one transaction for all tables: DELETE + COPY INTO each, check rows loaded = rows extracted;
     any failure rolls the whole push back (the old loader's TRUNCATE + COPY per table could leave
     LANDING half new, half old);
  4. REMOVE the run's staged files.
"""
from __future__ import annotations

from typing import Callable

from .settings import PROTECTED_SCHEMA, intake_settings

Log = Callable[[str], None]


class PushRefused(RuntimeError):
    pass


def check_target(isettings: dict) -> str:
    """Fully qualified target schema, or PushRefused if it would touch LANDING without the cutover switch."""
    if isettings["target_schema"] == PROTECTED_SCHEMA and not isettings["allow_landing_writes"]:
        raise PushRefused(
            f"intake.target_schema is {PROTECTED_SCHEMA}, which the hfc_dbt pipeline still loads. "
            "Use the shadow schema (LANDING_APP) until cutover, then set intake.allow_landing_writes: true."
        )
    return f'{isettings["database"]}.{isettings["target_schema"]}'


def check_login(src, cfg: dict) -> dict:
    """Refuse to push unless the session really is the intake login (never SVC_DBT / models refresh)."""
    who = src.whoami()
    want_user, want_role = (cfg.get("user") or "").upper(), (cfg.get("role") or "").upper()
    if (who.get("U") or "").upper() != want_user or (who.get("R") or "").upper() != want_role:
        raise PushRefused(f"Signed in as {who.get('U')} / {who.get('R')}, expected {want_user} / {want_role}.")
    if "INTAKE" not in want_role:
        raise PushRefused(f"connections.intake uses role {want_role}; intake must run as SVC_INTAKE_ROLE.")
    return who


def _rows_loaded(cur) -> int:
    cols = [d[0].lower() for d in (cur.description or [])]
    rows = cur.fetchall()
    if "rows_loaded" not in cols:
        return 0          # "Copy executed with 0 files processed."
    i = cols.index("rows_loaded")
    return sum(int(r[i] or 0) for r in rows)


def push(src, extracted, settings: dict, log: Log = print) -> dict[str, int]:
    """Load every parquet in `extracted` (an ExtractResult) into the target schema. Returns rows loaded per table."""
    isettings = intake_settings(settings)
    target = check_target(isettings)
    tables = list(extracted.parquet)
    if not tables:
        log("Nothing to push.")
        return {}
    db, compare = isettings["database"], isettings["compare_schema"]
    stage = f'{target}.{isettings["stage"]}'
    run_dir = f"@{stage}/{extracted.run_id}"
    shadow = isettings["target_schema"] != PROTECTED_SCHEMA

    cur = src.conn.cursor()
    try:
        cur.execute(f"CREATE STAGE IF NOT EXISTS {stage} FILE_FORMAT = (TYPE = PARQUET) "
                    "COMMENT = 'HFC-Application intake: parquet staged per run, removed after load'")
        if shadow:
            for t in tables:
                cur.execute(f"SHOW TABLES LIKE '{t}' IN SCHEMA {target}")
                if not cur.fetchall():
                    cur.execute(f"CREATE TABLE {target}.{t} LIKE {db}.{compare}.{t}")
                    log(f"Created {target}.{t} (LIKE {db}.{compare}.{t})")

        for t in tables:
            path = extracted.parquet[t].as_posix().replace("'", "\\'")
            cur.execute(f"PUT 'file://{path}' {run_dir} AUTO_COMPRESS = FALSE OVERWRITE = TRUE")
        log(f"Staged {len(tables)} parquet file(s) to {run_dir}")

        loaded: dict[str, int] = {}
        cur.execute("BEGIN")
        try:
            for t in tables:
                cur.execute(f"DELETE FROM {target}.{t}")
                cur.execute(f"""
                    COPY INTO {target}.{t}
                    FROM {run_dir}/{t}.parquet
                    FILE_FORMAT = (TYPE = 'PARQUET')
                    MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE
                    ON_ERROR = ABORT_STATEMENT
                    TRUNCATECOLUMNS = TRUE
                    FORCE = TRUE""")
                loaded[t] = _rows_loaded(cur)
                want = extracted.rows.get(t)
                if want is not None and loaded[t] != want:
                    raise RuntimeError(f"{t}: loaded {loaded[t]:,} rows, extracted {want:,}")
                log(f"  {t}: {loaded[t]:,} rows")
            cur.execute("COMMIT")
        except Exception:
            try:
                cur.execute("ROLLBACK")
            finally:
                log(f"Push rolled back: {target} unchanged.")
            raise
        log(f"Loaded {len(loaded)} table(s) into {target} in one transaction")
        return loaded
    finally:
        try:
            cur.execute(f"REMOVE {run_dir}/")
        except Exception:
            pass
        cur.close()
