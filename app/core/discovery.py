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


# --------------------------------------------------------------------------- L2 groups
L2_FILE = "HFC_Model - {name}"
L2_EXTS = (".xlsx", ".xlsm")
_SAFE_NAME = re.compile(r'[<>:"/\\|?*]')


def vertical_folder(root: Path, letter: str) -> Path | None:
    """The vertical folder for a sector letter, e.g. 'T_Transportation_Vertical' for T."""
    return company_folder(root, letter) if len(letter) == 1 else None


def vertical_name(folder: Path | None, letter: str) -> str:
    """'T_Transportation_Vertical' -> 'Transportation'."""
    name = company_name(folder, letter)
    return re.sub(r"\s+vertical$", "", name, flags=re.IGNORECASE).strip() or letter


def industry_by_letter(fresh: pd.DataFrame, prefixes: list[str] | None = None) -> dict[str, str]:
    """Lead letter (or prefix, e.g. RE) -> industry name (the Legend's INDUSTRY_NAME), the most common among
    the L3s starting with it. Default prefixes: every first letter."""
    if fresh is None or "INDUSTRY_NAME" not in fresh.columns:
        return {}
    df = fresh[["L3_CODE", "INDUSTRY_NAME"]].dropna()
    df = df[df["INDUSTRY_NAME"].astype(str).str.strip() != ""]
    if df.empty:
        return {}
    codes = df["L3_CODE"].astype(str).str.upper()
    names = df["INDUSTRY_NAME"].astype(str).str.strip()
    out = {}
    for p in prefixes or sorted(set(codes.str[0])):
        hit = names[codes.str.startswith(p.upper())]
        if len(hit):
            out[p.upper()] = hit.value_counts().index[0]
    return out


def letter_folders(settings: dict, root: Path | None = None) -> dict[str, Path]:
    """paths.l2_letter_dir subfolders named '<prefix> - <Industry>' (e.g. 'E - Equipment Rental', 'RE - Real
    Estate') -> {prefix: folder}. Letter L2s are saved in their prefix's folder."""
    raw = ((settings.get("paths") or {}).get("l2_letter_dir") or "").strip()
    if not raw:
        return {}
    base = expand_path(raw)
    if not base.is_absolute() and root is not None:
        base = root / base
    if not base.exists():
        return {}
    rx = re.compile(r"^([A-Za-z0-9]+)\s*-\s+\S")
    out = {}
    for p in sorted(base.iterdir()):
        m = rx.match(p.name)
        if p.is_dir() and m:
            out.setdefault(m.group(1).upper(), p)
    return out


def l2_rule(letters: list[str] | None = None, codes: list[str] | None = None) -> str:
    """The registry l3_codes value: 'prefix:E' / 'prefix:E,T' or 'ARCH, JEDT'."""
    if letters:
        return "prefix:" + ",".join(sorted({x.strip().upper() for x in letters if x.strip()}))
    return ", ".join(sorted({c.strip().upper() for c in codes or [] if c.strip()}))


def _rule_key(rule: str) -> str:
    raw = rule.strip().upper().replace(" ", "").replace(";", ",")
    head, _, rest = raw.partition(":") if raw.startswith("PREFIX:") else ("", "", raw)
    return head + ":" + ",".join(sorted(x for x in rest.split(",") if x))


def _l2_models_dir(root: Path, settings: dict, letters: list[str]) -> Path | None:
    """Where an L2 lives: one letter with a paths.l2_letter_dir folder -> that folder; else paths.l2_dir;
    else the vertical folder's .Models (one letter only)."""
    if len(letters) == 1:
        lf = letter_folders(settings, root).get(letters[0].upper())
        if lf:
            return lf
    raw = ((settings.get("paths") or {}).get("l2_dir") or "").strip()
    if raw:
        p = expand_path(raw)
        return p if p.is_absolute() else root / p
    if len(letters) == 1:
        v = vertical_folder(root, letters[0])
        return v / ".Models" if v else None
    return None


@dataclass
class L2Plan:
    """What a refresh of one L2 group will do, before it runs."""
    model_id: str
    name: str
    rule: str                        # registry l3_codes: prefix:E or a list
    codes: list[str]                 # resolved L3 codes
    target: Path | None
    action: str                      # update | create | no codes | no folder | no name | no template
    old_files: list[str] = field(default_factory=list)

    @property
    def can_run(self) -> bool:
        return self.action in ("update", "create")

    def describe(self) -> str:
        n = f"{len(self.codes)} L3s"
        if self.action == "update":
            return f"Update {self.target.name} ({n})"
        if self.action == "create":
            old = f" (old {', '.join(self.old_files)} left untouched)" if self.old_files else ""
            return f"Create {self.target.name} from the L2 template, then load {n}{old}"
        if self.action == "no codes":
            return "No L3 codes in Snowflake match this group"
        if self.action == "no name":
            return "Give the group a name (used in the file name)"
        if self.action == "no folder":
            return ("No place to put it: no vertical folder starting with the letter under Company Financials. "
                    "Set Settings > paths > l2_dir (e.g. 'L2 Models') to keep L2s in one folder.")
        return "No L2 template found - check Settings > paths > l2_template"


def plan_l2(root: Path, settings: dict, all_codes: list[str], letters: list[str] | None = None,
            codes: list[str] | None = None, name: str = "", registered: list | None = None,
            industries: dict[str, str] | None = None) -> L2Plan:
    """Plan an L2 by sector letter(s) (every L3 code starting with E) or by an explicit list of L3 codes.

    File: <dir>/HFC_Model - <name>.xlsx where <dir> is paths.l2_dir, or <letter vertical>/.Models.
    Name: typed > registered > the letter's industry name from Snowflake > vertical folder > the letter.
    A registered L2 with the same rule keeps its model_id, name and (if it exists) file.
    """
    letters = sorted({x.strip().upper() for x in letters or [] if x.strip()})
    rule = l2_rule(letters, codes)
    if letters:
        resolved = sorted(c for c in all_codes if any(str(c).upper().startswith(x) for x in letters))
    else:
        resolved = sorted({c.strip().upper() for c in codes or [] if c.strip()})
    share = sorted({c[0] for c in resolved}) if resolved else []
    home_letters = letters or (share if len(share) == 1 else [])

    reg = next((m for m in registered or [] if m.level == "L2" and _rule_key(m.l3_codes) == _rule_key(rule)), None)
    name = _SAFE_NAME.sub("", (name or "").strip()) or (reg.name if reg else "")
    if not name and len(letters) == 1:
        name = _SAFE_NAME.sub("", (industries or {}).get(letters[0], "")).strip()
    if not name and len(letters) == 1 and letters[0] in letter_folders(settings, root):
        name = letter_folders(settings, root)[letters[0]].name.split("-", 1)[1].strip()
    if not name and len(letters) == 1:
        name = vertical_name(vertical_folder(root, letters[0]), letters[0])
    model_id = "L2_" + ("".join(letters) if letters else re.sub(r"\W+", "_", name).strip("_").upper())
    if reg:
        model_id = reg.model_id
        f = reg.resolve_file(root)
        if f.exists() and not is_versioned(f.name):
            return L2Plan(model_id, name, rule, resolved, f, "update" if resolved else "no codes")

    if not resolved:
        return L2Plan(model_id, name or rule, rule, resolved, None, "no codes")
    if not name:
        return L2Plan(model_id, rule, rule, resolved, None, "no name")
    base = _l2_models_dir(root, settings, home_letters)
    if base is None:
        return L2Plan(model_id, name, rule, resolved, None, "no folder")

    stem = L2_FILE.format(name=name)
    existing = next((base / f"{stem}{e}" for e in L2_EXTS if (base / f"{stem}{e}").exists()), None)
    one_l2_folder = base.name == ".Models" or base in letter_folders(settings, root).values()
    if existing is None and one_l2_folder and base.exists() and letters:
        # a letter folder / vertical .Models holds one L2: take it whatever it was called
        hits = sorted(p for p in base.glob("HFC_Model - *.xls*") if not p.name.startswith("~$"))
        existing = hits[0] if len(hits) == 1 else None
    old = sorted(p.name for p in base.glob("HFoC_Group_Model*.xls*")) if base.exists() else []
    if existing:
        return L2Plan(model_id, name, rule, resolved, existing, "update", old)
    action = "create" if template_for(settings, "L2") else "no template"
    return L2Plan(model_id, name, rule, resolved, base / f"{stem}.xlsx", action, old)
