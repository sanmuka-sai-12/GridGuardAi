"""Verify v5.2 PostgreSQL transformation registry statuses and remediation tables."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text

from data_platform.db.session import get_database_url, is_postgres_available


def test_v5_2_postgres_registry_and_remediation_tables() -> None:
    url = get_database_url()
    if not is_postgres_available(url):
        pytest.skip("PostgreSQL container unavailable")

    eng = create_engine(url)
    try:
        with eng.connect() as cx:
            rows = cx.execute(
                text("SELECT script_path, code_sha256, status FROM metadata.transformation_registry")
            ).fetchall()
            by_script = {r[0]: (r[1], r[2]) for r in rows}

            assert by_script["data_platform/cleaning/cleaner.py"][1] == "SUPERSEDED"
            assert by_script["data_platform/standardization/standardizer.py"][1] == "SUPERSEDED"
            assert by_script["data_platform/validation/energy_physics/solar_root_cause_analyzer.py"][1] == "ACTIVE"
            assert by_script["data_platform/ml_readiness/nasa_feature_policy.py"][1] == "ACTIVE"

            assert cx.execute(text("SELECT COUNT(*) FROM quality.solar_correction_events WHERE dataset_version='v5.2'")).scalar_one() == 11744
            assert cx.execute(text("SELECT COUNT(*) FROM quality.solar_investigation_results WHERE dataset_version='v5.2'")).scalar_one() >= 8
            assert cx.execute(text("SELECT COUNT(*) FROM metadata.feature_exclusion_registry")).scalar_one() == 2
            assert cx.execute(text("SELECT COUNT(DISTINCT feature_name) FROM metadata.feature_audit_results WHERE task_id='nasa_battery_soh_cell_grouped'")).scalar_one() == 23
            assert cx.execute(text("SELECT COUNT(*) FROM metadata.remediation_runs WHERE dataset_version='v5.2' AND status='COMPLETED'")).scalar_one() >= 1
    finally:
        eng.dispose()
