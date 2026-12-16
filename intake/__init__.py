"""Intake: Excel -> parquet -> Snowflake, run from the app or `python -m intake.load`.

Headless (no Streamlit imports). Reuses the top-level `core` package (settings, SnowflakeSource).

Defaults are safe: parquet only, or a shadow schema (intake.target_schema, default HFC_DATA.LANDING_APP).
Writing HFC_DATA.LANDING needs intake.target_schema: LANDING + intake.allow_landing_writes: true, which is
how it runs live since 15 Dec 2026 (replacing hfc_dbt 01_* + 02).
"""
