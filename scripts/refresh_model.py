"""Refresh L3 models by code, or one L2 group by letter / list, from PowerShell.

    .venv\\Scripts\\python scripts\\refresh_model.py BLIN            # create-or-update BLIN
    .venv\\Scripts\\python scripts\\refresh_model.py BLIN --plan     # only show what would happen
    .venv\\Scripts\\python scripts\\refresh_model.py BLIN IVIK       # several at once

    .venv\\Scripts\\python scripts\\refresh_model.py --l2 E                 # L2 of every L3 starting with E
    .venv\\Scripts\\python scripts\\refresh_model.py --l2 E --plan          # only show what would happen
    .venv\\Scripts\\python scripts\\refresh_model.py --l2 E --rebuild       # start the L2 again from the template
    .venv\\Scripts\\python scripts\\refresh_model.py --l2 E --with-l3s      # its L3 models first, then the L2
    .venv\\Scripts\\python scripts\\refresh_model.py MFMF MFHE --l2 --name "Mfg"   # L2 of a list of L3s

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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # repo root -> core

from core import config, registry  # noqa: E402
from core.discovery import industry_by_letter, plan_l2, plan_l3, template_for  # noqa: E402
from core.refresh import refresh_l2_group, refresh_l3_codes  # noqa: E402
from core.refresh_log import RefreshLog  # noqa: E402
from core.sources import SnowflakeSource  # noqa: E402


def log(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("codes", nargs="*", help="L3 code(s), e.g. BLIN (with --l2 and no letter: the L2's list)")
    ap.add_argument("--plan", action="store_true", help="show what would happen; touch nothing")
    ap.add_argument("--l2", nargs="?", const="", metavar="LETTERS",
                    help="refresh an L2: by letter(s) (E, or E,T) or, with no letter, the L3 codes given")
    ap.add_argument("--name", default="", help="L2 group name (default: the letter's industry name)")
    ap.add_argument("--rebuild", action="store_true", help="L2: replace it with a fresh template copy first")
    ap.add_argument("--with-l3s", action="store_true", help="L2: refresh the group's L3 models first")
    args = ap.parse_args()
    if args.l2 is None and not args.codes:
        ap.error("give L3 code(s), or --l2 <letter>")

    settings = config.load_settings()
    if settings.get("demo_mode"):
        log("Settings are in demo mode - turn it off on the Settings page (or in config/settings.yaml) first.")
        return 2
    root = config.models_root(settings)
    log(f"Models root: {root}")
    log(f"L3 template: {template_for(settings, 'L3') or 'NOT FOUND'}")

    if args.l2 is not None:
        return run_l2(args, settings, root)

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


def run_l2(args, settings: dict, root: Path) -> int:
    log(f"L2 template: {template_for(settings, 'L2') or 'NOT FOUND'}")
    reg_path = registry.registry_file(settings)
    registered = registry.load_models(reg_path, active_only=False)
    tokens = [x for x in args.l2.replace(" ", "").split(",") if x]
    from core.discovery import letter_folders
    prefixes = set(letter_folders(settings, root))
    letters = tokens if tokens and all(len(x) == 1 or x.upper() in prefixes for x in tokens) else []
    list_codes = [] if letters else tokens + list(args.codes)
    source = SnowflakeSource(settings.get("snowflake", {}))
    try:
        fresh = source.freshness()
        all_codes = sorted(fresh["L3_CODE"].dropna().unique())
        plan = plan_l2(root, settings, all_codes, letters=letters or None,
                       codes=list_codes or None, name=args.name, registered=registered,
                       industries=industry_by_letter(fresh, letters or None))
        log(f"{plan.name}: {plan.describe()}")
        log(f"L3s: {', '.join(plan.codes) or '-'}")
        if plan.target:
            log(f"File: {plan.target}")
        l3s = []
        if args.with_l3s:
            for p in (plan_l3(root, c, settings) for c in plan.codes):
                log(f"  {p.code}: {p.describe()}")
                if p.can_run:
                    l3s.append(p.code)
        if args.plan or not plan.can_run:
            return 0 if plan.can_run or args.plan else 1
        results = refresh_l2_group(plan, settings, source, RefreshLog(settings, source), fresh=fresh, log=log,
                                   rebuild=args.rebuild, l3_codes=l3s, registered=registered,
                                   registry_path=reg_path)
    finally:
        source.close()
    print()
    for r in results:
        rc = r.record
        print(f"{'OK  ' if r.ok else 'FAIL'}  {r.model.level} {r.model.name:<20} {rc.TB_ROWS or 0:>9,} TB rows  "
              f"through {rc.THROUGH_PERIOD}  {rc.SECONDS}s  {rc.MESSAGE}")
        print(f"      {rc.FILE_PATH}")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
