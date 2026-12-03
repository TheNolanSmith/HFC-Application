"""Find L3 model files on the synced SharePoint drive, and create new ones from the template.

Convention (Company Financials):
    <models_root>/<CODE>_<Company name>/.Models/<CODE>_TB (Adjusted TB).xlsx    <- new template (target)
    <models_root>/<CODE>_<Company name>/.Models/<CODE>_TBv6.0 (Adjusted TB).xlsm <- old template (never written)

Old-style files carry a version in the name ("_TBv6.0", "_TBv1.0 ... - Tim"). New-template files never do.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .config import expand_path

DEFAULT_L3_PATTERN = ".Models/{code}_TB (Adjusted TB).xlsx"
NEW_L3_NAMES = ("{code}_TB (Adjusted TB).xlsx", "{code}_TB (Adjusted TB).xlsm")
_VERSIONED = re.compile(r"_TB\s*v\d+(\.\d+)*", re.IGNORECASE)


def is_versioned(name: str) -> bool:
    """True for old-style models, e.g. 'BLIN_TBv6.0 (Adjusted TB).xlsm'."""
    return bool(_VERSIONED.search(name))


def company_folder(root: Path, code: str) -> Path | None:
    """Folder whose name starts with the code followed by _, space or - (e.g. 'IVIK_Viking_Plastics')."""
    if not root.exists():
        return None
    rx = re.compile(rf"^{re.escape(code)}[\s_\-]", re.IGNORECASE)
    hits = sorted(p for p in root.iterdir() if p.is_dir() and rx.match(p.name))
    return hits[0] if hits else None


def company_name(folder: Path | None, code: str) -> str:
    if folder and "_" in folder.name:
        return folder.name.split("_", 1)[1].replace("_", " ").strip() or code
    return code


def l3_target(root: Path, code: str, pattern: str = DEFAULT_L3_PATTERN) -> Path | None:
    folder = company_folder(root, code)
    return folder / pattern.format(code=code) if folder else None


def new_model_in(models_dir: Path, code: str) -> Path | None:
    """The existing new-template model in a .Models folder (.xlsx preferred, .xlsm accepted)."""
    for name in NEW_L3_NAMES:
        p = models_dir / name.format(code=code)
        if p.exists():
            return p
    return None


def old_versions(target: Path) -> list[str]:
    """Old-template (versioned) workbooks next to the target, e.g. IVIK_TBv6.0 (Adjusted TB).xlsm."""
    if not target.parent.exists():
        return []
    code = target.name.split("_")[0]
    return sorted(p.name for p in target.parent.glob(f"{code}*.xls*")
                  if is_versioned(p.name) and not p.name.startswith("~$"))


def template_for(settings: dict, level: str) -> Path | None:
    """Configured template; if that file has been renamed, the '... NEW <level>' file in the same folder."""
    raw = (settings.get("paths") or {}).get(f"{level.lower()}_template") or ""
    if not raw:
        return None
    p = expand_path(raw)
    if p.exists():
        return p
    if p.parent.exists():
        hits = sorted(q for q in p.parent.glob(f"* NEW {level.upper()}.xls*") if not q.name.startswith("~$"))
        if hits:
            return hits[0]
    return None


def create_from_template(template: Path, target: Path) -> Path:
    if target.exists():
        raise FileExistsError(f"{target} already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template, target)
    return target


@dataclass
class L3Plan:
    """What a refresh of one L3 code will do, before it runs."""
    code: str
    name: str
    folder: Path | None
    target: Path | None
    action: str                      # update | create | no folder | no template
    old_files: list[str] = field(default_factory=list)

    @property
    def can_run(self) -> bool:
        return self.action in ("update", "create")

    def describe(self) -> str:
        if self.action == "update":
            return f"Update {self.target.name}"
        if self.action == "create":
            old = f" (old-style {', '.join(self.old_files)} left untouched)" if self.old_files else ""
            return f"Create {self.target.name} from the L3 template, then load it{old}"
        if self.action == "no folder":
            return f"No company folder starting with '{self.code}_' under Company Financials"
        return "No L3 template found - check Settings > paths > l3_template"


def plan_l3(root: Path, code: str, settings: dict) -> L3Plan:
    code = code.strip().upper()
    folder = company_folder(root, code)
    if folder is None:
        return L3Plan(code, code, None, None, "no folder")
    models_dir = folder / ".Models"
    existing = new_model_in(models_dir, code)
    target = existing or folder / DEFAULT_L3_PATTERN.format(code=code)
    old = old_versions(target)
    if existing:
        return L3Plan(code, company_name(folder, code), folder, existing, "update", old)
    action = "create" if template_for(settings, "L3") else "no template"
    return L3Plan(code, company_name(folder, code), folder, target, action, old)


def discover_l3(root: Path, fresh: pd.DataFrame, pattern: str = DEFAULT_L3_PATTERN,
                stale_months: int = 6) -> pd.DataFrame:
    """One row per L3 code in Snowflake with where its new-template model should live."""
    newest = fresh["LATEST_PERIOD"].max() if len(fresh) else None
    rows = []
    for r in fresh.itertuples(index=False):
        code = r.L3_CODE
        folder = company_folder(root, code)
        existing = new_model_in(folder / ".Models", code) if folder else None
        target = existing or (folder / pattern.format(code=code) if folder else None)
        months_behind = None
        if newest is not None and r.LATEST_PERIOD is not None:
            months_behind = (newest.year - r.LATEST_PERIOD.year) * 12 + newest.month - r.LATEST_PERIOD.month
        rows.append({
            "L3": code,
            "Folder": folder.name if folder else "",
            "Model": "exists" if existing else ("will create from template" if folder else "no company folder"),
            "Old versions": ", ".join(old_versions(target)) if target else "",
            "Data through": r.LATEST_PERIOD,
            "Active": bool(folder) and (months_behind is None or months_behind <= stale_months),
            "file_path": str(target.relative_to(root)) if target else "",
            "name": company_name(folder, code),
        })
    return pd.DataFrame(rows)
