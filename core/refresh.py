"""Refresh one or many models: back up -> pull from Snowflake -> write -> log."""
from __future__ import annotations

import shutil
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import pandas as pd

from .config import SECTIONS, backups_dir, layout_for, models_root
from .discovery import L2Plan, L3Plan, create_from_template, is_versioned, new_model_in, old_versions, plan_l3, template_for
from .excel_writer import make_writer
from .refresh_log import RefreshLog, RunRecord, new_id
from .registry import Model, upsert_model

Log = Callable[[str], None]


@dataclass
class Result:
    model: Model
    record: RunRecord

    @property
    def ok(self) -> bool:
        return self.record.STATUS == "SUCCESS"


def combined_hash(sub: pd.DataFrame) -> str | None:
    """One fingerprint for all of a model's L3 codes (None if the freshness query has no DATA_HASH)."""
    h = sub.sort_values("L3_CODE")["DATA_HASH"].tolist() if "DATA_HASH" in sub else []
    if not h or any(x is None for x in h):
        return None
    import hashlib
    return hashlib.md5("|".join(f"{c}:{x}" for c, x in zip(sorted(sub["L3_CODE"]), h)).encode()).hexdigest()


def backup(path: Path, dest_root: Path, model_id: str, keep: int = 5) -> Path:
    dest = dest_root / model_id
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = dest / f"{stamp}__{path.name}"
    shutil.copy2(path, target)
    old = sorted(dest.glob(f"*__{path.name}"), reverse=True)[max(1, int(keep)):]
    for p in old:
        try:
            p.unlink()
        except OSError:
            pass
    return target


def refresh_models(
    models: list[Model],
    settings: dict,
    source,
    refresh_log: RefreshLog,
    fresh: pd.DataFrame | None = None,
    log: Log = print,
    on_done: Callable[[Result], None] | None = None,
    rebuild: set[str] | frozenset = frozenset(),
) -> list[Result]:
    """Refresh models in order L3s first, then L2s. One Excel instance for the whole batch.

    rebuild: model_ids to start again from a fresh template copy (the old file is backed up first and
    put back if the run fails)."""
    if fresh is None:
        log("Checking data freshness in Snowflake")
        fresh = source.freshness()
    all_codes = fresh["L3_CODE"].tolist()
    root = models_root(settings)
    batch_id = new_id() if len(models) > 1 else ""
    ordered = sorted(models, key=lambda m: (0 if m.level == "L3" else 1, m.name))
    results: list[Result] = []

    with make_writer(settings) as writer:
        for i, m in enumerate(ordered, 1):
            log(f"── [{i}/{len(ordered)}] {m.level} · {m.name}")
            codes = m.resolve_codes(all_codes)
            path = m.resolve_file(root)
            rec = RunRecord(
                MODEL_ID=m.model_id, MODEL_NAME=m.name, LEVEL=m.level, L3_CODES=",".join(codes),
                FILE_PATH=str(path), STARTED_AT=datetime.now().replace(microsecond=0), BATCH_ID=batch_id,
            )
            created = False
            rebuilt_from: Path | None = None
            try:
                if is_versioned(path.name):
                    raise ValueError(f"{path.name} is an old-style (versioned) model - the app only writes to "
                                     f"the new template. Point this model at <CODE>_TB (Adjusted TB).xlsx.")
                if (m.level == "L3" and not path.exists() and codes
                        and path.stem.upper() == f"{codes[0]}_TB (ADJUSTED TB)"):
                    alt = new_model_in(path.parent, codes[0])  # same new-template name saved as .xlsm
                    if alt:
                        path = alt
                        rec.FILE_PATH = str(path)
                if not path.exists():
                    tmpl = template_for(settings, m.level)
                    if tmpl is None:
                        raise FileNotFoundError(f"Model file not found: {path}")
                    if not path.parent.parent.exists():
                        raise FileNotFoundError(f"Company folder not found: {path.parent.parent}")
                if not codes:
                    raise RuntimeError(f"No L3 codes resolved from '{m.l3_codes}'")
                sub = fresh[fresh["L3_CODE"].isin(codes)]
                rec.THROUGH_PERIOD = sub["LATEST_PERIOD"].max() if len(sub) else None
                rec.DATA_LOADED_AT = sub["LAST_LOADED_AT"].max() if len(sub) else None
                rec.DATA_HASH = combined_hash(sub)
                if isinstance(rec.DATA_LOADED_AT, pd.Timestamp):
                    rec.DATA_LOADED_AT = rec.DATA_LOADED_AT.to_pydatetime()

                frames = {}
                for section in SECTIONS:
                    lay = layout_for(settings, m.level, section)
                    if lay is None:
                        continue
                    log(f"Pulling {m.level} {section.upper()} for {len(codes)} code(s)")
                    df = source.export(m.level, section, codes)
                    if df is None:
                        log(f"No sql/refresh/{m.level}_{section}.sql - skipping {section}")
                        continue
                    frames[section] = (lay, df)
                if "tb" not in frames:
                    raise RuntimeError(f"No TB export for {m.level} - check sql/refresh/{m.level}_tb.sql")
                if frames["tb"][1].empty:
                    raise RuntimeError("TB export returned 0 rows - refusing to wipe the model's TB.")
                if "legend" in frames and frames["legend"][1].empty:
                    log("Warning: Legend export returned 0 rows - leaving the Legend sheet as it is")
                    frames.pop("legend")

                if m.model_id in rebuild and path.exists():
                    if template_for(settings, m.level) is None:
                        raise FileNotFoundError(f"No {m.level} template to rebuild from - check Settings > paths")
                    rebuilt_from = backup(path, backups_dir(settings), m.model_id,
                                          settings.get("paths", {}).get("keep_backups", 5))
                    log(f"Backed up to {rebuilt_from}; rebuilding from the {m.level} template")
                    path.unlink()
                if not path.exists():
                    create_from_template(template_for(settings, m.level), path)
                    created = True
                    log(f"{'Rebuilt' if rebuilt_from else 'Created'} {path.name} from template")
                    olds = old_versions(path)
                    if olds:
                        log(f"Old-style model(s) left untouched: {', '.join(olds)}")
                else:
                    b = backup(path, backups_dir(settings), m.model_id, settings.get("paths", {}).get("keep_backups", 5))
                    log(f"Backed up to {b}")
                clear = [lay.sheet for sec in ("legend",) if created and sec not in frames
                         and (lay := layout_for(settings, m.level, sec))]
                counts = writer.write(path, frames, log=log, clear_sheets=clear)
                rec.TB_ROWS = counts.get("tb")
                rec.LEGEND_ROWS = counts.get("legend")
                note = "Rebuilt from template. " if rebuilt_from else ("New model from template. " if created else "")
                rec.finish("SUCCESS", note + f"Through {rec.THROUGH_PERIOD}")
                log(f"✓ Done in {rec.SECONDS}s")
            except Exception as e:
                if created and path.exists():  # don't leave a half-built new model behind
                    try:
                        path.unlink()
                    except OSError:
                        pass
                if rebuilt_from and not path.exists():  # put the old model back
                    try:
                        shutil.copy2(rebuilt_from, path)
                        log(f"Restored the previous {path.name} from backup")
                    except OSError:
                        log(f"Could not restore {path.name} - copy it back from {rebuilt_from}")
                rec.finish("FAILED", f"{type(e).__name__}: {e}")
                log(f"✗ {type(e).__name__}: {e}")
                log(traceback.format_exc(limit=3))
            refresh_log.write(rec)
            res = Result(m, rec)
            results.append(res)
            if on_done:
                on_done(res)
    return results


# --------------------------------------------------------------------------- pick any L3 by code
def l3_model_for(code: str, settings: dict, registered: list[Model] | None = None) -> tuple[Model, L3Plan]:
    """A Model for one L3 code, pointed at its new-template file (existing, or to be created).

    Works whether or not the code is in the registry; a registry row keeps its model_id and name,
    but the file is always the new-template one, never an old v-numbered file.
    """
    root = models_root(settings)
    plan = plan_l3(root, code, settings)
    reg = next((m for m in registered or [] if m.level == "L3"
                and [c.upper() for c in m.resolve_codes([])] == [plan.code]), None)
    if plan.target is None:
        file_path = f"{plan.code}_TB (Adjusted TB).xlsx"
    else:
        try:
            file_path = str(plan.target.relative_to(root))
        except ValueError:
            file_path = str(plan.target)
    model = Model(
        model_id=reg.model_id if reg else f"L3_{plan.code}",
        level="L3",
        name=reg.name if reg else plan.name,
        l3_codes=plan.code,
        file_path=file_path,
        active=True,
        notes=reg.notes if reg else "",
    )
    return model, plan


def refresh_l3_codes(
    codes: list[str],
    settings: dict,
    source,
    refresh_log: RefreshLog,
    fresh: pd.DataFrame | None = None,
    log: Log = print,
    on_done: Callable[[Result], None] | None = None,
    registered: list[Model] | None = None,
    registry_path: Path | None = None,
) -> list[Result]:
    """Refresh L3 models chosen by code. First run creates the new-template model from the template;
    later runs update it. Each success is added to / updated in the registry so the Status board sees it."""
    models = []
    for c in codes:
        m, plan = l3_model_for(c, settings, registered)
        log(f"{plan.code}: {plan.describe()}")
        models.append(m)
    results = refresh_models(models, settings, source, refresh_log, fresh=fresh, log=log, on_done=on_done)
    register_results(results, settings, registry_path)
    return results


def register_results(results: list[Result], settings: dict, registry_path: Path | None) -> None:
    """Add / update each successful model in the registry so the Status board sees it."""
    if registry_path is None:
        return
    root = models_root(settings)
    for r in results:
        if r.ok:
            fp = Path(r.record.FILE_PATH)
            try:
                fp = fp.relative_to(root)
            except ValueError:
                pass
            upsert_model(Model(r.model.model_id, r.model.level, r.model.name, r.model.l3_codes, str(fp),
                               True, r.model.notes), registry_path)


# --------------------------------------------------------------------------- pick any L2 by letter / list
def l2_model_for(plan: L2Plan, settings: dict) -> Model:
    root = models_root(settings)
    try:
        file_path = str(plan.target.relative_to(root))
    except ValueError:
        file_path = str(plan.target)
    return Model(plan.model_id, "L2", plan.name, plan.rule, file_path, True, "")


def refresh_l2_group(
    plan: L2Plan,
    settings: dict,
    source,
    refresh_log: RefreshLog,
    fresh: pd.DataFrame | None = None,
    log: Log = print,
    on_done: Callable[[Result], None] | None = None,
    rebuild: bool = False,
    l3_codes: list[str] | None = None,
    registered: list[Model] | None = None,
    registry_path: Path | None = None,
) -> list[Result]:
    """Refresh one L2 group chosen by letter or list. First run creates HFC_Model - <name>.xlsx from the
    L2 template; rebuild=True starts an existing one again from the template. l3_codes (optional) refreshes
    those L3 models first in the same batch. Successes are registered."""
    if not plan.can_run:
        raise ValueError(f"{plan.name}: {plan.describe()}")
    log(f"{plan.name}: {plan.describe()}")
    models = []
    for c in l3_codes or []:
        m, p = l3_model_for(c, settings, registered)
        if p.can_run:
            models.append(m)
        else:
            log(f"{p.code}: skipped - {p.describe()}")
    l2 = l2_model_for(plan, settings)
    models.append(l2)
    results = refresh_models(models, settings, source, refresh_log, fresh=fresh, log=log, on_done=on_done,
                             rebuild={l2.model_id} if rebuild else frozenset())
    register_results(results, settings, registry_path)
    return results
