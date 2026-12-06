"""Domain classifier mapping raw missing signals into energy-meaningful missingness categories."""

from __future__ import annotations

from typing import Any


def classify_missing_finding(finding: dict[str, Any]) -> str:
    """Classify a missing-data finding without conflating outages with sensor drops."""
    tbl = str(finding.get("table_name", "")).lower()
    col = str(finding.get("column_name", "")).lower()
    sig = str(finding.get("signal_type", "")).lower()

    if sig == "zero_voltage_power_cut" or "zero_voltage" in col:
        return "POWER_CUT_OUTAGE_EVENT"
    if "outage" in tbl and col == "expected_sync_date":
        return "SCHEDULED_OR_INDEFINITE_OUTAGE_OPEN_END"
    if "grid_sentinel" in tbl and "psp_" in col:
        return "STRUCTURAL_POST_DATE_UNAVAILABLE"
    if "wind_gen_er_mu" in col or "wind_gen_ner_mu" in col or "max_ace_mw" in col:
        return "STRUCTURAL_REGIONAL_UNREPORTED"
    if "godishala" in tbl and col in {"f1_load_kw", "f2_load_kw", "f3_load_kw", "f4_load_kw", "frequency_hz"}:
        return "UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL"
    if col.endswith("_flag") or "freeze" in col or "corrupt" in col:
        return "SPARSE_EVENT_FLAG_COLUMN"
    if "lag_" in col or "rolling_" in col:
        return "MODEL_LAG_WARMUP_NULL"
    if "nldc" in tbl and any(k in col for k in ("inertia", "sys_in", "spare_")):
        return "LEGACY_TELEMETRY_OPTIONAL_METRIC"
    if "forecast" in tbl or "open_meteo_era5" in tbl or "weather" in tbl:
        return "METEOROLOGICAL_SENSOR_OR_CHANNEL_NULL"
    return "SENSOR_OR_REPORTING_GAP"
