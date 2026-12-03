"""Refresh one or more L3 models by code, from PowerShell.

    .venv\\Scripts\\python scripts\\refresh_model.py BLIN            # create-or-update BLIN
    .venv\\Scripts\\python scripts\\refresh_model.py BLIN --plan     # only show what would happen
    .venv\\Scripts\\python scripts\\refresh_model.py BLIN IVIK       # several at once

First run for a company with only an old v-numbered model creates <CODE>_TB (Adjusted TB).xlsx from the
L3 template and loads it; later runs update that file (recreating it only if it goes missing).
Uses config/settings.yaml, the same Snowflake sign-in and run log as the app, and adds the model to
config/models.csv after a successful run. Close the workbook in Excel first.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from core import config, registry  # noqa: E402
from core.discovery import plan_l3, template_for  # noqa: E402
from core.refresh import refresh_l3_codes  # noqa: E402
from core.refresh_log import RefreshLog  # noqa: E402
from core.sources import SnowflakeSource  # noqa: E402


def log(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("codes", nargs="+", help="L3 code(s), e.g. BLIN")
    ap.add_argument("--plan", action="store_true", help="show what would happen; touch nothing")
    args = ap.parse_args()

    settings = config.load_settings()
    if settings.get("demo_mode"):
        log("Settings are in demo mode - turn it off on the Settings page (or in config/settings.yaml) first.")
        return 2
    root = config.models_root(settings)
    log(f"Models root: {root}")
    log(f"L3 template: {template_for(settings, 'L3') or 'NOT FOUND'}")

    plans = [plan_l3(root, c, settings) for c in args.codes]
    for p in plans:
        log(f"{p.code}: {p.describe()}")
    runnable = [p.code for p in plans if p.can_run]
    if args.plan or not runnable:
        return 0 if runnable or args.plan else 1

    source = SnowflakeSource(settings.get("snowflake", {}))
    try:
        reg_path = registry.registry_file(settings)
        results = refresh_l3_codes(runnable, settings, source, RefreshLog(settings, source), log=log,
                                   registered=registry.load_models(reg_path, active_only=False),
                                   registry_path=reg_path)
    finally:
        source.close()
    print()
    for r in results:
        rc = r.record
        print(f"{'OK  ' if r.ok else 'FAIL'}  {r.model.l3_codes:<6} {rc.TB_ROWS or 0:>9,} TB rows  "
              f"through {rc.THROUGH_PERIOD}  {rc.SECONDS}s  {rc.MESSAGE}")
        print(f"      {rc.FILE_PATH}")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
