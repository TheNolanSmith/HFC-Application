"""Set up and switch the app's Snowflake service logins (one per function).

    .venv\\Scripts\\python scripts\\service_login.py create all
        Makes a key pair per login (SVC_MODELS_REFRESH, SVC_INTAKE,
        SVC_TRANSFORM) in ~/.snowflake/keys, keeps each passphrase in Windows
        Credential Manager, and writes data\\service_login\\setup_ALL_READY.sql: the three
        sql\\admin templates with the public keys filled in, plus the read-only
        checks (setup_checks.sql). Copied to the clipboard: paste into
        Snowsight, Run All as ACCOUNTADMIN, download the last result as CSV.
        Existing keys are reused (--force replaces them). `create <USER>` does one.

    .venv\\Scripts\\python scripts\\service_login.py activate all
        Signs in as each login and proves it: it can read and write what it
        needs and is refused everything else. Each login that passes is saved
        to config\\settings.yaml under connections.<function> (old file backed
        up to data\\); SVC_MODELS_REFRESH also becomes the app's sign-in.
        Add --check-only to test without saving. `activate <USER>` does one.

Nothing secret is written to the repo: the private keys live outside it and are
encrypted; their passphrases are only in Credential Manager.
"""
from __future__ import annotations

import argparse
import base64
import secrets
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # repo root -> core

from core import config  # noqa: E402
from core.sources import KEYRING_SERVICE, SnowflakeSource, dbt_profile_settings  # noqa: E402

KEY_DIR = Path.home() / ".snowflake" / "keys"

# One entry per function. role/warehouse/namespace are what the app connects with.
# Check lists (run by activate, all as the login itself):
#   can_read     must succeed
#   can_write    must succeed (probes only: WHERE 1 = 0 inserts, or create + drop)
#   must_refuse  must fail (each is harmless even if it were allowed)
#   must_see     schemas that must show at least one table
#   cannot_see   schemas that must show no tables (an error or an empty list both pass)
# {landing_table} is filled in with the first table found in HFC_DATA.LANDING.
LOGINS = {
    "SVC_MODELS_REFRESH": {
        "function": "models_refresh",
        "template": "setup_models_refresh.sql",
        "role": "SVC_MODELS_REFRESH_ROLE",
        "warehouse": "HFC_WH_MODELS_REFRESH",
        "database": "HFC_DATA",
        "schema": "MARTS",
        "app_default": True,   # the app's current sign-in (top-level snowflake block)
        "can_read": [
            "SELECT COUNT(*) FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS",
            "SELECT COUNT(*) FROM HFC_DATA.MARTS.MART_ACCOUNT_ACTUALS_DETAILS",
            "SELECT COUNT(*) FROM HFC_DATA.MARTS.MART_CLOSING_PURCHASE_INFO",
            "SELECT COUNT(*) FROM HFC_DATA.ADMIN.MODEL_REFRESH_LOG",
        ],
        "must_refuse": [
            "DELETE FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS WHERE 1 = 0",
            "UPDATE HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS SET COMPANY_NAME = COMPANY_NAME WHERE 1 = 0",
            "DELETE FROM HFC_DATA.ADMIN.MODEL_REFRESH_LOG WHERE 1 = 0",
            "CREATE TABLE HFC_DATA.MARTS.HFC_APP_WRITE_PROBE (X INT)",
            "CREATE TABLE HFC_DATA.ADMIN.HFC_APP_WRITE_PROBE (X INT)",
        ],
        "cannot_see": ["HFC_DATA.CORE", "HFC_DATA.LANDING", "HFC_DATA.STAGING"],
    },
    "SVC_INTAKE": {
        "function": "intake",
        "template": "setup_intake.sql",
        "role": "SVC_INTAKE_ROLE",
        "warehouse": "HFC_WH_INTAKE",
        "database": "HFC_DATA",
        "schema": "LANDING",
        "must_see": ["HFC_DATA.LANDING"],
        "can_read": ["SELECT COUNT(*) FROM HFC_DATA.LANDING.{landing_table}"],
        "can_write": [
            "INSERT INTO HFC_DATA.LANDING.{landing_table} SELECT * FROM HFC_DATA.LANDING.{landing_table} WHERE 1 = 0",
            "CREATE TABLE HFC_DATA.INTAKE.HFC_APP_WRITE_PROBE (X INT)",
        ],
        "must_refuse": [
            "DELETE FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS WHERE 1 = 0",
            "CREATE TABLE HFC_DATA.MARTS.HFC_APP_WRITE_PROBE (X INT)",
            "CREATE TABLE HFC_DATA.CORE.HFC_APP_WRITE_PROBE (X INT)",
            "CREATE TABLE HFC_DATA.STAGING.HFC_APP_WRITE_PROBE (X INT)",
        ],
        "cannot_see": ["HFC_DATA.STAGING", "HFC_DATA.SNAPSHOTS", "HFC_DATA.CORE", "HFC_DATA.MARTS"],
    },
    "SVC_TRANSFORM": {
        "function": "transform",
        "template": "setup_transform.sql",
        "role": "SVC_TRANSFORM_ROLE",
        "warehouse": "HFC_WH_TRANSFORM",
        "database": "HFC_DATA",
        "schema": "STAGING",
        "must_see": ["HFC_DATA.LANDING"],
        "can_read": ["SELECT COUNT(*) FROM HFC_DATA.LANDING.{landing_table}"],
        # temporary: gone at sign-out, and not caught by STAGING's future ownership grants
        "can_write": ["CREATE TEMPORARY TABLE HFC_DATA.STAGING.HFC_APP_WRITE_PROBE (X INT)"],
        "must_refuse": [
            "INSERT INTO HFC_DATA.LANDING.{landing_table} SELECT * FROM HFC_DATA.LANDING.{landing_table} WHERE 1 = 0",
            "DELETE FROM HFC_DATA.LANDING.{landing_table} WHERE 1 = 0",
            "CREATE TABLE HFC_DATA.LANDING.HFC_APP_WRITE_PROBE (X INT)",
            "CREATE TABLE HFC_DATA.ADMIN.HFC_APP_WRITE_PROBE (X INT)",
        ],
        "cannot_see": ["HFC_DATA.INTAKE", "HFC_DATA.ADMIN"],
    },
}
ALL = list(LOGINS)   # build order: models refresh, intake, transform
CHECKS_TEMPLATE = "setup_checks.sql"


def say(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def key_path(user: str) -> Path:
    return KEY_DIR / f"{user}.p8"


# ----------------------------------------------------------------------------- create
def _public_key(user: str, force: bool) -> str | None:
    """Make (or reuse) the user's encrypted key; return the base64 public key."""
    import keyring
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    path = key_path(user)
    if path.exists() and not force:
        passphrase = keyring.get_password(KEYRING_SERVICE, user)
        if not passphrase:
            say(f"{user}: key exists ({path}) but its passphrase is not in Credential Manager. Re-run with --force.")
            return None
        private = serialization.load_pem_private_key(path.read_bytes(), passphrase.encode())
        say(f"{user}: reusing key {path}  (--force to replace)")
    else:
        KEY_DIR.mkdir(parents=True, exist_ok=True)
        passphrase = secrets.token_urlsafe(32)
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        path.write_bytes(private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(passphrase.encode()),
        ))
        keyring.set_password(KEYRING_SERVICE, user, passphrase)
        say(f"{user}: new key {path} (encrypted; passphrase in Credential Manager)")
    return base64.b64encode(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()


def create(users: list[str], force: bool) -> int:
    parts = []
    for user in users:
        pub = _public_key(user, force)
        if pub is None:
            return 1
        template = config.SQL_DIR / "admin" / LOGINS[user]["template"]
        parts.append(template.read_text(encoding="utf-8").replace("{{RSA_PUBLIC_KEY}}", pub))
    parts.append((config.SQL_DIR / "admin" / CHECKS_TEMPLATE).read_text(encoding="utf-8")
                 .replace("{{CHECK_WAREHOUSE}}", LOGINS[users[0]]["warehouse"]))
    sql = "\n\n".join(p.rstrip() for p in parts) + "\n"

    name = "ALL" if len(users) > 1 else users[0]
    out = config.DATA_DIR / "service_login" / f"setup_{name}_READY.sql"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(sql, encoding="utf-8")
    say(f"Setup SQL ready ({', '.join(users)}): {out}")
    try:
        subprocess.run(["clip"], input=sql, text=True, check=True)
        say("Copied to the clipboard. Snowsight > new worksheet > paste > Run All (as ACCOUNTADMIN).")
    except Exception:
        say("Open that file, paste it into Snowsight, Run All (as ACCOUNTADMIN).")
    say("Download the last result as CSV to data\\service_login\\setup_check.csv.")
    say(f"Then run:  .venv\\Scripts\\python scripts\\service_login.py activate {'all' if len(users) > 1 else users[0]}")
    return 0


# ----------------------------------------------------------------------------- activate
def _account() -> str:
    s = config.load_settings().get("snowflake", {})
    if s.get("account"):
        return s["account"]
    return dbt_profile_settings({"dbt_profile": s.get("dbt_profile") or "hfc_dbt"})["account"]


def login_settings(user: str) -> dict:
    spec = LOGINS[user]
    return {
        "account": _account(),
        "user": user,
        "authenticator": "snowflake_jwt",
        "private_key_file": "~/.snowflake/keys/" + key_path(user).name,
        "role": spec["role"],
        "warehouse": spec["warehouse"],
        "database": spec["database"],
        "schema": spec["schema"],
    }


def _landing_table(src) -> str | None:
    try:
        df = src.query("SHOW TABLES IN SCHEMA HFC_DATA.LANDING")
    except Exception:
        return None
    if df.empty:
        return None
    col = next(c for c in df.columns if c.lower() == "name")
    return '"' + str(df[col].iloc[0]).replace('"', '""') + '"'


def _drop_probe(src, sql: str) -> None:
    for kind in ("TABLE", "VIEW"):
        marker = f"CREATE {kind} "
        if sql.startswith(marker):
            name = sql[len(marker):].split(" ")[0]
            try:
                src.execute(f"DROP {kind} IF EXISTS {name}")
            except Exception:
                pass


def check(user: str) -> tuple[bool, dict]:
    """Sign in as the login and prove it: reads and writes it needs work, the rest is refused."""
    spec = LOGINS[user]
    cfg = login_settings(user)
    say(f"---- {user}")
    try:
        src = SnowflakeSource(cfg)
        who = src.whoami()
    except Exception as e:
        say(f"Could not sign in as {user}: {e}")
        say("Has the setup SQL been run in Snowsight? (service_login.py create prints it.)")
        return False, cfg
    ok = True
    say(f"Signed in as {who.get('U')} · role {who.get('R')} · warehouse {who.get('W')}")
    if (who.get("R"), who.get("W")) != (spec["role"], spec["warehouse"]):
        say("  FAIL  role/warehouse are not the expected ones")
        ok = False

    sec = src.query("SELECT CURRENT_SECONDARY_ROLES() AS S").iloc[0, 0]
    if '"roles":""' in str(sec).replace(" ", ""):
        say("  ok    no secondary roles in the session")
    else:
        say(f"  FAIL  session has secondary roles: {sec}")
        ok = False

    for schema in spec.get("must_see", []):
        try:
            n = len(src.query(f"SHOW TABLES IN SCHEMA {schema}"))
        except Exception:
            n = 0
        say(f"  {'ok  ' if n else 'FAIL'}  sees {n} tables in {schema}")
        ok = ok and bool(n)

    lists = {k: spec.get(k, []) for k in ("can_read", "can_write", "must_refuse")}
    if any("{landing_table}" in s for v in lists.values() for s in v):
        table = _landing_table(src)
        if table is None:
            say("  FAIL  no table visible in HFC_DATA.LANDING to test against")
            src.close()
            return False, cfg
        lists = {k: [s.replace("{landing_table}", table) for s in v] for k, v in lists.items()}

    for sql in lists["can_read"]:
        try:
            n = src.query(sql).iloc[0, 0]
            say(f"  ok    reads   {sql.split('FROM ')[1]}  ({n:,} rows)")
        except Exception as e:
            say(f"  FAIL  cannot read {sql.split('FROM ')[1]}: {e}")
            ok = False

    for sql in lists["can_write"]:
        try:
            src.execute(sql)
            say(f"  ok    writes  {sql.split(' SELECT')[0].split(' (')[0][:70]}")
        except Exception as e:
            say(f"  FAIL  cannot write: {sql[:70]}: {e}")
            ok = False
        _drop_probe(src, sql)

    for sql in lists["must_refuse"]:
        try:
            src.execute(sql)
        except Exception:
            say(f"  ok    refused {sql.split(' WHERE')[0].split(' SELECT')[0][:70]}")
            continue
        say(f"  FAIL  ALLOWED  {sql}  <- this login can write; fix the grants before using it")
        ok = False
        _drop_probe(src, sql)

    for schema in spec.get("cannot_see", []):
        try:
            n = len(src.query(f"SHOW TABLES IN SCHEMA {schema}"))
        except Exception:
            n = 0
        if n:
            say(f"  FAIL  can see {n} tables in {schema}  <- broader than it should be")
            ok = False
        else:
            say(f"  ok    cannot see {schema}")
    src.close()
    return ok, cfg


def activate(users: list[str], check_only: bool) -> int:
    results = {u: check(u) for u in users}
    passed = [u for u, (ok, _) in results.items() if ok]
    failed = [u for u in users if u not in passed]
    say("----")
    if failed:
        say(f"FAILED: {', '.join(failed)}  (not saved)")
    if not passed:
        say("settings.yaml is unchanged.")
        return 1
    if check_only:
        say(f"Passed: {', '.join(passed)}  (--check-only: settings.yaml unchanged)")
        return 1 if failed else 0

    sf = config.SETTINGS_FILE
    raw = yaml.safe_load(sf.read_text(encoding="utf-8")) if sf.exists() else {}
    raw = raw or {}
    if sf.exists():
        backup = config.DATA_DIR / "settings_backups" / f"settings.backup-{datetime.now():%Y%m%d-%H%M%S}.yaml"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sf, backup)
        say(f"Old settings backed up: {backup}")
    for user in passed:
        spec, cfg = LOGINS[user], results[user][1]
        # one block per function, for the app's re-engineering (plan step 4)
        raw.setdefault("connections", {})[spec["function"]] = dict(cfg)
        if spec.get("app_default"):
            raw.setdefault("snowflake", {}).update(cfg)
            for stale in ("dbt_profile", "dbt_target", "dbt_profiles_path", "private_key"):
                raw["snowflake"].pop(stale, None)   # no fallback to the dbt login
            raw.setdefault("logging", {})["snowflake_table"] = "HFC_DATA.ADMIN.MODEL_REFRESH_LOG"
            say(f"App now signs in as {user}. Quit and reopen the app to pick it up.")
    config.save_settings(raw)
    say(f"Saved to settings.yaml (connections): {', '.join(passed)}")
    return 1 if failed else 0


def _users(arg: str) -> list[str]:
    return ALL if arg == "all" else [arg]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["create", "activate"])
    ap.add_argument("user", choices=["all"] + sorted(LOGINS))
    ap.add_argument("--force", action="store_true", help="create: replace existing keys")
    ap.add_argument("--check-only", action="store_true", help="activate: test only, do not save")
    a = ap.parse_args()
    users = _users(a.user)
    return create(users, a.force) if a.action == "create" else activate(users, a.check_only)


if __name__ == "__main__":
    sys.exit(main())
