"""Intake: Excel -> parquet -> Snowflake, run from the app or `python -m intake.load`.

Headless (no Streamlit imports). Reuses app/core (settings, SnowflakeSource), imported as `core`
the same way the app and tests do.

Defaults are safe: parquet only, or a shadow schema (intake.target_schema, default HFC_DATA.LANDING_APP).
Writing HFC_DATA.LANDING needs intake.target_schema: LANDING + intake.allow_landing_writes: true, which is
how it runs live since 15 Dec 2026 (replacing hfc_dbt 01_* + 02).
"""
import sys
from pathlib import Path

_APP = Path(__file__).resolve().parents[1] / "app"
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))
