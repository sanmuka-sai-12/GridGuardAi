"""Tests for NASA Battery SOH v5.2 feature policy, allowlist enforcement, and ModelReady outputs."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from data_platform.config import load_pipeline_config
from data_platform.ml_readiness import run_model_ready_audit
from data_platform.ml_readiness.nasa_feature_policy import (
    NASA_APPROVED_FEATURES,
    filter_nasa_predictors,
    validate_nasa_predictors,
)


def test_nasa_feature_policy_blocks_excluded_and_unapproved() -> None:
    assert validate_nasa_predictors(list(NASA_APPROVED_FEATURES)) is True

    with pytest.raises(ValueError, match="NASA SOH leakage detected"):
        validate_nasa_predictors([*NASA_APPROVED_FEATURES, "mat_step_index"])

    with pytest.raises(ValueError, match="NASA SOH leakage detected"):
        validate_nasa_predictors([*NASA_APPROVED_FEATURES, "event_order_type"])

    with pytest.raises(ValueError, match="allowlist violation"):
        validate_nasa_predictors([*NASA_APPROVED_FEATURES, "mystery_unreviewed_feature"])

    df = pd.DataFrame({c: [1.0] for c in [*NASA_APPROVED_FEATURES, "mat_step_index"]})
    filtered = filter_nasa_predictors(df, list(NASA_APPROVED_FEATURES))
    assert list(filtered.columns) == list(NASA_APPROVED_FEATURES)


def test_v5_2_nasa_model_ready_pass_clean(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    nasa_dir = root / "data" / "versions" / "v5.2" / "model_ready" / "nasa_battery_soh_cell_grouped"
    for fname in ("train.parquet", "val.parquet", "test.parquet", "features.parquet", "target.parquet", "feature_contract.json", "leakage_audit.json", "split_manifest.json"):
        assert (nasa_dir / fname).exists()

    contract = json.loads((nasa_dir / "feature_contract.json").read_text(encoding="utf-8"))
    assert contract["excluded_features"] == ["mat_step_index", "event_order_type"]
    assert len(contract["approved_features"]) == 21
    assert validate_nasa_predictors(contract["approved_features"]) is True

    con = duckdb.connect()
    try:
        cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{(nasa_dir / 'train.parquet').as_posix()}')").fetchall()]
        assert "mat_step_index" not in cols
        assert "event_order_type" not in cols
    finally:
        con.close()

    cfg = load_pipeline_config(config_path=root / "config_v5_1" / "pipeline.yaml", dataset_version="v5.2")
    audit = run_model_ready_audit(cfg, reference_version="v5.2", report_dir=tmp_path)
    assert audit["verdict_counts"]["FAIL_LEAKAGE_DETECTED"] == 0
    by_task = {t["task_name"]: t for t in audit["tasks"]}
    assert by_task["nasa_battery_soh_cell_grouped"]["verdict"] == "PASS_CLEAN"
