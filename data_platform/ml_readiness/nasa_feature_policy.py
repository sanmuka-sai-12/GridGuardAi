"""NASA Battery SOH Feature Policy & Explicit Allowlist Validator (IMP-06 / Task B)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pandas as pd


NASA_EXCLUDED_FEATURES: frozenset[str] = frozenset({
    "mat_step_index",
    "event_order_type",
    "event_order_chronological",
    "capacity_ah",
    "initial_capacity_ah",
    "assigned_checkpoint_cycle",
    "label_charge_count",
    "start_abs_time_s",
    "end_abs_time_s",
    "battery",
    "event_type",
    "source_file",
    "is_initial_capacity_available_at_prediction_time",
})

NASA_EXCLUSION_REASONS: dict[str, str] = {
    "mat_step_index": "Monotonic cumulative MATLAB experimental protocol step counter (r=-0.9701 with SOH; encodes experiment timeline progression).",
    "event_order_type": "Sequential event counter within protocol (r=-0.9739 with SOH, 24,325 distinct ordinals on RW9; leaks protocol age).",
}

# Explicit audited allowlist of the 21 genuine pulse-level electro-thermal predictors
NASA_APPROVED_FEATURES: tuple[str, ...] = (
    "event_type_discharge",
    "sample_count",
    "duration_s",
    "current_mean_a",
    "current_abs_mean_a",
    "current_throughput_signed_ah",
    "throughput_magnitude_ah",
    "energy_signed_wh",
    "energy_magnitude_wh",
    "power_mean_signed_w",
    "power_mean_magnitude_w",
    "voltage_start",
    "voltage_end",
    "voltage_delta_signed",
    "dq_dv_max_ahpv",
    "voltage_pdf_std",
    "voltage_pdf_min",
    "voltage_pdf_q75",
    "voltage_pdf_q90",
    "voltage_pdf_max",
    "voltage_pdf_skew",
)

NASA_FEATURE_CATEGORIES: dict[str, tuple[str, str]] = {
    "event_type_discharge": ("operating_mode", "Categorical step mode indicator available prior to/during pulse."),
    "sample_count": ("pulse_telemetry", "Count of telemetry samples within completed pulse event window (prediction at event end)."),
    "duration_s": ("pulse_telemetry", "Elapsed duration of pulse event (s) available at end of pulse step."),
    "current_mean_a": ("current_measurement", "Direct mean current measurement (A) during pulse event."),
    "current_abs_mean_a": ("current_measurement", "Direct mean absolute current measurement (A) during pulse event."),
    "current_throughput_signed_ah": ("current_measurement", "Step delta charge throughput (Ah) measured within single <=300s pulse, not lifetime cumulative capacity."),
    "throughput_magnitude_ah": ("current_measurement", "Unsigned pulse charge magnitude (Ah) within event window."),
    "energy_signed_wh": ("energy_measurement", "Signed pulse electrical energy (Wh) within event window."),
    "energy_magnitude_wh": ("energy_measurement", "Unsigned pulse electrical energy (Wh) within event window."),
    "power_mean_signed_w": ("power_measurement", "Mean signed power (W) measured within pulse event."),
    "power_mean_magnitude_w": ("power_measurement", "Mean absolute power (W) measured within pulse event."),
    "voltage_start": ("voltage_measurement", "Initial terminal voltage (V) at start of pulse event."),
    "voltage_end": ("voltage_measurement", "Final terminal voltage (V) at end of pulse event."),
    "voltage_delta_signed": ("voltage_measurement", "Signed terminal voltage shift during pulse event."),
    "dq_dv_max_ahpv": ("differential_capacity", "Peak dQ/dV differential capacity curve indicator from measured voltage-charge trace within pulse (non-cumulative)."),
    "voltage_pdf_std": ("voltage_distribution", "Within-pulse terminal voltage histogram standard deviation."),
    "voltage_pdf_min": ("voltage_distribution", "Minimum voltage observed during pulse window."),
    "voltage_pdf_q75": ("voltage_distribution", "75th percentile pulse voltage."),
    "voltage_pdf_q90": ("voltage_distribution", "90th percentile pulse voltage."),
    "voltage_pdf_max": ("voltage_distribution", "Maximum voltage observed during pulse window."),
    "voltage_pdf_skew": ("voltage_distribution", "Skewness of pulse voltage probability density."),
}


def validate_nasa_predictors(feature_columns: list[str] | tuple[str, ...]) -> bool:
    """Enforce both explicit exclusion list and explicit allowlist on NASA SOH predictors."""
    cols = list(feature_columns)
    leaked = set(cols) & (NASA_EXCLUDED_FEATURES | {"soh_percent"})
    if leaked:
        raise ValueError(f"NASA SOH leakage detected: {sorted(leaked)}")
    unapproved = set(cols) - set(NASA_APPROVED_FEATURES)
    if unapproved:
        raise ValueError(f"NASA SOH predictor allowlist violation (unreviewed features): {sorted(unapproved)}")
    return True


def filter_nasa_predictors(df: pd.DataFrame, feature_columns: list[str] | tuple[str, ...]) -> pd.DataFrame:
    """Validate and return only approved NASA SOH predictor columns present in DataFrame."""
    validate_nasa_predictors(feature_columns)
    safe_features = [c for c in feature_columns if c in df.columns]
    return df[safe_features].copy()


def audit_all_nasa_predictors(
    train_pq: Path,
    test_pq: Path,
    *,
    task_id: str = "nasa_battery_soh_cell_grouped",
    audit_run_id: str,
    recorded_at: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Inspect all 23 historical NASA predictors on RW9/RW11 and produce exclusion + audit tables."""
    con = duckdb.connect()
    try:
        qp_tr = str(train_pq).replace("\\", "/").replace("'", "''")
        qp_te = str(test_pq).replace("\\", "/").replace("'", "''")
        schema_cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{qp_tr}')").fetchall()]

        exclusions: list[dict[str, Any]] = []
        audits: list[dict[str, Any]] = []

        target_features = [c for c in schema_cols if c not in ("event_timestamp", "cell_group_id", "soh_percent")]
        for feat in target_features:
            r_tr = float(con.execute(f'SELECT CORR(TRY_CAST("{feat}" AS DOUBLE), soh_percent) FROM read_parquet(\'{qp_tr}\')').fetchone()[0] or 0.0)
            r_te = float(con.execute(f'SELECT CORR(TRY_CAST("{feat}" AS DOUBLE), soh_percent) FROM read_parquet(\'{qp_te}\')').fetchone()[0] or 0.0)

            if feat in ("mat_step_index", "event_order_type"):
                reason = NASA_EXCLUSION_REASONS[feat]
                exclusions.append(
                    {
                        "exclusion_id": f"{task_id}:{feat}",
                        "task_id": task_id,
                        "feature_name": feat,
                        "feature_status": "EXCLUDED",
                        "exclusion_reason": reason,
                        "target_correlation": round(r_tr, 5),
                        "audit_run_id": audit_run_id,
                        "recorded_at": recorded_at,
                    }
                )
                audits.append(
                    {
                        "audit_id": f"{audit_run_id}:{task_id}:{feat}",
                        "task_id": task_id,
                        "feature_name": feat,
                        "feature_category": "experimental_protocol_counter",
                        "feature_status": "EXCLUDED",
                        "decision": "EXCLUDE_LEAKAGE",
                        "target_correlation": round(r_tr, 5),
                        "rationale": reason,
                        "audit_run_id": audit_run_id,
                        "recorded_at": recorded_at,
                    }
                )
            elif feat in NASA_APPROVED_FEATURES:
                cat, desc = NASA_FEATURE_CATEGORIES[feat]
                audits.append(
                    {
                        "audit_id": f"{audit_run_id}:{task_id}:{feat}",
                        "task_id": task_id,
                        "feature_name": feat,
                        "feature_category": cat,
                        "feature_status": "ACTIVE",
                        "decision": "RETAIN_APPROVED",
                        "target_correlation": round(r_tr, 5),
                        "rationale": f"{desc} Cross-cell Pearson r: train(RW9)={r_tr:.4f}, test(RW11)={r_te:.4f}.",
                        "audit_run_id": audit_run_id,
                        "recorded_at": recorded_at,
                    }
                )
    finally:
        con.close()

    return exclusions, audits
