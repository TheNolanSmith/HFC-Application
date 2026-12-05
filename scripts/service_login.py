"""Set up and switch the app's Snowflake service logins (one per function).

    .venv\\Scripts\\python scripts\\service_login.py create   SVC_MODELS_REFRESH
        Makes a key pair in ~/.snowflake/keys, keeps the passphrase in Windows
        Credential Manager, and writes data\\setup_SVC_MODELS_REFRESH_READY.sql
        (template from sql\\admin with the public key filled in) and copies it to
        the clipboard. Paste it into Snowsight and Run All as ACCOUNTADMIN.

    .venv\\Scripts\\python scripts\\service_login.py activate SVC_MODELS_REFRESH
        Signs in as that login and proves it: it can read what it needs and is
        refused when it tries to write. Only if every check passes does it point
        config\\settings.yaml at the login (old file backed up to data\\).
        Add --check-only to test without switching.

Nothing secret is written to the repo: the private key lives outside it and is
encrypted; its passphrase is only in Credential Manager.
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from core import config  # noqa: E402
from core.sources import KEYRING_SERVICE, SnowflakeSource, dbt_profile_settings  # noqa: E402

KEY_DIR = Path.home() / ".snowflake" / "keys"

# One entry per function. role/warehouse/namespace are what the app connects with.
LOGINS = {
    "SVC_MODELS_REFRESH": {
        "template": "setup_models_refresh.sql",
        "role": "SVC_MODELS_REFRESH_ROLE",
        "warehouse": "HFC_WH_MODELS_REFRESH",
        "database": "HFC_DATA",
        "schema": "MARTS",
        # must succeed
        "can_read": [
            "SELECT COUNT(*) FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS",
            "SELECT COUNT(*) FROM HFC_DATA.MARTS.MART_ACCOUNT_ACTUALS_DETAILS",
            "SELECT COUNT(*) FROM HFC_DATA.MARTS.MART_CLOSING_PURCHASE_INFO",
            "SELECT COUNT(*) FROM HFC_DATA.ADMIN.MODEL_REFRESH_LOG",
        ],
        # must be refused (each is harmless even if it were allowed: WHERE 1 = 0)
        "must_refuse": [
            "DELETE FROM HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS WHERE 1 = 0",
            "UPDATE HFC_DATA.MARTS.MART_ENTITY_COMPANY_DETAILS SET COMPANY_NAME = COMPANY_NAME WHERE 1 = 0",
            "DELETE FROM HFC_DATA.ADMIN.MODEL_REFRESH_LOG WHERE 1 = 0",
            "CREATE TABLE HFC_DATA.MARTS.HFC_APP_WRITE_PROBE (X INT)",
            "CREATE TABLE HFC_DATA.ADMIN.HFC_APP_WRITE_PROBE (X INT)",
        ],
        # scope: these must show no tables (an error or an empty list both pass)
        "cannot_see": ["HFC_DATA.CORE", "HFC_DATA.LANDING", "HFC_DATA.STAGING"],
    },
}


def say(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def key_path(user: str) -> Path:
    return KEY_DIR / f"{user}.p8"


# ----------------------------------------------------------------------------- create
def create(user: str, force: bool) -> int:
    import keyring
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    spec = LOGINS[user]
    path = key_path(user)
    if path.exists() and not force:
        say(f"Key already exists: {path}  (reusing it; pass --force to replace)")
        passphrase = keyring.get_password(KEYRING_SERVICE, user)
        if not passphrase:
            say("...but its passphrase is not in Credential Manager. Re-run with --force.")
            return 1
        private = serialization.load_pem_private_key(path.read_bytes(), passphrase.encode())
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
        say(f"New key written: {path} (encrypted; passphrase saved in Credential Manager)")

    pub = base64.b64encode(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()

    template = config.SQL_DIR / "admin" / spec["template"]
    sql = template.read_text(encoding="utf-8").replace("{{RSA_PUBLIC_KEY}}", pub)
    out = config.DATA_DIR / f"setup_{user}_READY.sql"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(sql, encoding="utf-8")
    say(f"Setup SQL ready: {out}")
    try:
        subprocess.run(["clip"], input=sql, text=True, check=True)
        say("Copied to the clipboard. Snowsight > new worksheet > paste > Run All (as ACCOUNTADMIN).")
    except Exception:
        say("Open that file, paste it into Snowsight, Run All (as ACCOUNTADMIN).")
    say(f"Then run:  .venv\\Scripts\\python scripts\\service_login.py activate {user}")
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


def activate(user: str, check_only: bool) -> int:
    spec = LOGINS[user]
    cfg = login_settings(user)
    src = SnowflakeSource(cfg)
    ok = True
    try:
        who = src.whoami()
    except Exception as e:
        say(f"Could not sign in as {user}: {e}")
        say("Has the setup SQL been run in Snowsight? (service_login.py create prints it.)")
        return 1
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

    for sql in spec["can_read"]:
        try:
            n = src.query(sql).iloc[0, 0]
            say(f"  ok    reads   {sql.split('FROM ')[1]}  ({n:,} rows)")
        except Exception as e:
            say(f"  FAIL  cannot read {sql.split('FROM ')[1]}: {e}")
            ok = False

    for sql in spec["must_refuse"]:
        try:
            src.execute(sql)
        except Exception as e:
            say(f"  ok    refused {sql.split(' WHERE')[0][:70]}")
            continue
        say(f"  FAIL  ALLOWED  {sql}  <- this login can write; fix the grants before using it")
        ok = False
        if sql.startswith("CREATE TABLE"):
            try:
                src.execute("DROP TABLE IF EXISTS " + sql.split("CREATE TABLE ")[1].split(" (")[0])
            except Exception:
                pass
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

    if not ok:
        say("Not switched. settings.yaml is unchanged.")
        return 1
    if check_only:
        say("All checks passed (--check-only: settings.yaml unchanged).")
        return 0

    sf = config.SETTINGS_FILE
    raw = yaml.safe_load(sf.read_text(encoding="utf-8")) if sf.exists() else {}
    if sf.exists():
        backup = config.DATA_DIR / f"settings.backup-{datetime.now():%Y%m%d-%H%M%S}.yaml"
        shutil.copy2(sf, backup)
        say(f"Old settings backed up: {backup}")
    raw.setdefault("snowflake", {}).update(cfg)
    raw.setdefault("logging", {})["snowflake_table"] = "HFC_DATA.ADMIN.MODEL_REFRESH_LOG"
    config.save_settings(raw)
    say(f"settings.yaml now signs in as {user}. Quit and reopen the app to pick it up.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["create", "activate"])
    ap.add_argument("user", choices=sorted(LOGINS))
    ap.add_argument("--force", action="store_true", help="create: replace an existing key")
    ap.add_argument("--check-only", action="store_true", help="activate: test only, do not switch")
    a = ap.parse_args()
    return create(a.user, a.force) if a.action == "create" else activate(a.user, a.check_only)


if __name__ == "__main__":
    sys.exit(main())
