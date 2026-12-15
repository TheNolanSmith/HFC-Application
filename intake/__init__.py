"""Intake: Excel -> parquet -> Snowflake, run from the app or `python -m intake.load`.

Headless (no Streamlit imports). Reuses app/core (settings, SnowflakeSource), imported as `core`
the same way the app and tests do.

While the hfc_dbt pipeline is still the system of record, intake loads a shadow schema
(intake.target_schema, default HFC_DATA.LANDING_APP) and compares it with HFC_DATA.LANDING.
Writing LANDING itself needs intake.allow_landing_writes: true (cutover).
"""
import sys
from pathlib import Path

_APP = Path(__file__).resolve().parents[1] / "app"
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))
