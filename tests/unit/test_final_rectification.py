"""Targeted regression tests for the 10 final rectification items and v3 readiness."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from data_platform.config import load_pipeline_config
from data_platform.discovery.scanner import SourceFileRecord
from data_platform.ingestion.runner import IngestionResult, run_milestone2
from data_platform.logging_utils import redact_data, redact_secrets
from data_platform.model_preparation.model_prep import (
    TASK_SPECS,
    _is_forecast_issue_time_safe_col,
    _prepare_single_task,
)
from data_platform.orchestration.pipeline_runner import run_full_pipeline
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry
from data_platform.reporting.integrity_audit import run_integrity_audit
from data_platform.reporting.observability import _load_report_json
from data_platform.transformations.silver_builder import StandardizationContext, _build_battery_silver
from data_platform.versioning import generate_version_manifest, verify_version_manifest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _setup_workspace(tmp_path: Path, dataset_version: str = "v2"):
    shutil.copytree(REPO_ROOT / "config", tmp_path / "config", dirs_exist_ok=True)
    for d in ("raw", "bronze", "cleaned", "silver", "gold", "features", "model_ready", "quality_reports", "quarantine", "logs", "metadata"):
        (tmp_path / "data" / d).mkdir(parents=True, exist_ok=True)
    (tmp_path / "logs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "metadata").mkdir(parents=True, exist_ok=True)
    return load_pipeline_config(project_root=tmp_path, dataset_version=dataset_version)


# 1. effective_stage_sync preserves disabled (False), optional (None), required (True)
def test_fix1_effective_stage_sync_modes(tmp_path: Path):
    _setup_workspace(tmp_path, "v1")
    observed: list[object] = []

    def fake_stage(**kw):
        observed.append(kw.get("sync_postgres"))
        return {"ok": True}

    with patch("data_platform.orchestration.pipeline_runner.generate_master_reports", return_value={"data_pipeline_validated": True, "summary_counts": {}}):
        # Default v1 optional mode (project_root=None, sync_postgres=None) -> passes None to stages
        with patch("data_platform.orchestration.pipeline_runner.load_pipeline_config", return_value=load_pipeline_config(project_root=tmp_path, dataset_version="v1")):
            run_full_pipeline(project_root=None, stages=["silver"], dataset_version="v1", stage_overrides={"silver": fake_stage})
        # Disabled mode
        run_full_pipeline(project_root=tmp_path, stages=["silver"], sync_postgres=False, dataset_version="v1", stage_overrides={"silver": fake_stage})
        # Required mode
        run_full_pipeline(project_root=tmp_path, stages=["silver"], sync_postgres=True, dataset_version="v1", stage_overrides={"silver": fake_stage})

    assert observed == [None, False, True]


# 2. Frozen manifest protection & generic SHA-256 verification
def test_fix2_manifest_overwrite_protection_and_malformed_rejection(tmp_path: Path):
    cfg = _setup_workspace(tmp_path, "v3")
    (cfg.silver_dir / "x.parquet").parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"a": [1]}), cfg.silver_dir / "x.parquet")

    m = generate_version_manifest(dataset_version="v3", project_root=tmp_path)
    assert m["artifact_count"] == 1
    assert verify_version_manifest(dataset_version="v3", project_root=tmp_path)["status"] == "passed"

    with pytest.raises(FileExistsError):
        generate_version_manifest(dataset_version="v3", project_root=tmp_path)

    mpath = tmp_path / "metadata" / "versions" / "v3_manifest.json"
    mpath.write_text("{}", encoding="utf-8")
    assert verify_version_manifest(dataset_version="v3", project_root=tmp_path)["status"] == "failed"

    mpath.write_text("{not-json", encoding="utf-8")
    assert verify_version_manifest(dataset_version="v3", project_root=tmp_path)["status"] == "failed"


# 3. Symlink / junction rejection in versioned paths
def test_fix3_rejects_symlink_version_directory(tmp_path: Path):
    shutil.copytree(REPO_ROOT / "config", tmp_path / "config", dirs_exist_ok=True)
    (tmp_path / "data" / "silver").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "versions").mkdir(parents=True, exist_ok=True)
    v2_link = tmp_path / "data" / "versions" / "v2"
    try:
        os.symlink(tmp_path / "data", v2_link, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host")

    with pytest.raises(ValueError, match="Symlink or junction not permitted"):
        load_pipeline_config(project_root=tmp_path, dataset_version="v2")


# 4. Incremental ingestion A -> B -> A and multi-output rollback
def test_fix4_ingestion_a_b_a_and_rollback(tmp_path: Path):
    cfg = _setup_workspace(tmp_path, "v1")
    raw_dir = tmp_path / "data" / "raw" / "src"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_f = raw_dir / "series.csv"

    def _rec(content: bytes) -> SourceFileRecord:
        raw_f.write_bytes(content)
        return SourceFileRecord(
            source_file_id="sf_aba",
            dataset_id="d1",
            dataset_family="demand",
            relative_path="data/raw/src/series.csv",
            file_name="series.csv",
            extension=".csv",
            file_size_bytes=len(content),
            modified_time="2026-01-01T00:00:00Z",
            sha256=hashlib.sha256(content).hexdigest(),
            source_format="csv",
            classification_status="classified",
            is_duplicate_content=False,
            duplicate_group_id="",
            ingestion_status="pending",
            discovery_time="2026-01-01T00:00:00Z",
        )

    class EchoConnector:
        def __init__(self, config, logger=None):
            self.config = config

        def ingest(self, rec):
            out = self.config.bronze_dir / "src" / "series.parquet"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw_f.read_bytes())
            return [IngestionResult(
                dataset_id=rec.dataset_id, source_file_id=rec.source_file_id,
                source_path=rec.relative_path, file_hash=rec.sha256,
                ingestion_timestamp="2026-01-01T00:00:00Z", source_format="csv",
                detected_encoding="utf-8", detected_delimiter=",", sheet_name="",
                row_count=1, column_count=1, ingestion_status="ingested",
                duration_seconds=0.01, bronze_output_path=out.relative_to(tmp_path).as_posix(),
            )]

    # A
    rec_a = _rec(b"vA")
    with (
        patch("data_platform.ingestion.runner.discover_sources", return_value=([rec_a], {})),
        patch("data_platform.ingestion.runner.write_discovery_outputs"),
        patch("data_platform.ingestion.runner.select_connector", return_value=EchoConnector(cfg)),
    ):
        s1 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert s1["files_processed"] == 1
    assert (cfg.bronze_dir / "src" / "series.parquet").read_bytes() == b"vA"

    # B
    rec_b = _rec(b"vB")
    with (
        patch("data_platform.ingestion.runner.discover_sources", return_value=([rec_b], {})),
        patch("data_platform.ingestion.runner.write_discovery_outputs"),
        patch("data_platform.ingestion.runner.select_connector", return_value=EchoConnector(cfg)),
    ):
        s2 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert s2["files_processed"] == 1
    assert (cfg.bronze_dir / "src" / "series.parquet").read_bytes() == b"vB"

    # Revert to A: must re-ingest A instead of skipping with B on disk!
    rec_a2 = _rec(b"vA")
    with (
        patch("data_platform.ingestion.runner.discover_sources", return_value=([rec_a2], {})),
        patch("data_platform.ingestion.runner.write_discovery_outputs"),
        patch("data_platform.ingestion.runner.select_connector", return_value=EchoConnector(cfg)),
    ):
        s3 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert s3["files_processed"] == 1
    assert s3["files_skipped"] == 0
    assert (cfg.bronze_dir / "src" / "series.parquet").read_bytes() == b"vA"


# 5. Explicit task-specific forecasting allowlist (no substring bypass)
def test_fix5_explicit_allowlist_rejects_synthetic_names():
    assert _is_forecast_issue_time_safe_col("lag_1h", "demand_forecasting") is True
    assert _is_forecast_issue_time_safe_col("future_target_lag_1h", "demand_forecasting") is False
    assert _is_forecast_issue_time_safe_col("centered_rolling_mean", "solar_forecasting") is False
    assert _is_forecast_issue_time_safe_col("wind_lag_1h", "demand_forecasting") is False


# 6. Cross-file battery true_delta_ess_kwh continuity
def test_fix6_battery_cross_file_true_delta_ess(tmp_path: Path):
    cfg = _setup_workspace(tmp_path, "v2")
    bdir = cfg.cleaned_dir / "battery"
    bdir.mkdir(parents=True, exist_ok=True)
    f1 = bdir / "d1.parquet"
    f2 = bdir / "d2.parquet"

    pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "timestamp": pd.to_datetime(["2024-01-01 23:59:00"]),
        "state_of_charge_pct": [50.0], "battery_power_kw": [1.0],
        "load_power_kw": [2.0], "pv_power_kw": [1.0], "ess_max_kwh": [100.0],
        "quality_flag": ["clean"],
    }), preserve_index=False), f1)
    pq.write_table(pa.Table.from_pandas(pd.DataFrame({
        "timestamp": pd.to_datetime(["2024-01-02 00:00:00", "2024-01-02 00:05:00"]),
        "state_of_charge_pct": [52.0, 55.0], "battery_power_kw": [1.0, 1.0],
        "load_power_kw": [2.0, 2.0], "pv_power_kw": [1.0, 1.0], "ess_max_kwh": [100.0, 100.0],
        "quality_flag": ["clean", "clean"],
    }), preserve_index=False), f2)

    ctx = StandardizationContext(standard_units={}, conversions={}, column_mappings={}, state_aliases={})
    recs = [{"dataset_id": "battery_telemetry", "bronze_output_path": f"data/bronze/battery/{f.name}", "file_name": f.name, "relative_path": f"data/raw/battery/{f.name}"} for f in (f1, f2)]
    _build_battery_silver(cfg, ctx, recs, [])
    out = pq.read_table(cfg.silver_dir / "india" / "battery" / "battery_observations.parquet").to_pandas()
    assert out.loc[1, "true_delta_ess_kwh"] == pytest.approx(2.0)  # 52.0 - 50.0 across file boundary
    assert pd.isna(out.loc[2, "true_delta_ess_kwh"])  # 5-min gap -> NaN


# 7. Strict chronological split boundaries
def test_fix7_rejects_overlapping_split_timestamps(tmp_path: Path):
    cfg = _setup_workspace(tmp_path, "v2")
    cfg.features_dir.mkdir(parents=True, exist_ok=True)
    # 10 rows with duplicate timestamps at split boundary
    ts = pd.to_datetime(["2024-01-01 00:00:00"] * 10)
    df = pd.DataFrame({
        "timestamp_hour": ts,
        "demand_mw": [100.0 + i for i in range(10)],
        "lag_1h": [100.0] * 10,
        "hour": [0] * 10,
    })
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), cfg.features_dir / "demand_hourly_features.parquet")
    spec = next(s for s in TASK_SPECS if s.task_name == "demand_forecasting")
    with pytest.raises(ValueError, match="Chronological split boundary violation"):
        _prepare_single_task(spec, cfg, "2026-01-01T00:00:00Z")


# 8. Complete credential redaction (unquoted spaces, numeric tokens, multi-@ URLs)
def test_fix8_redacts_unquoted_spaces_numeric_tokens_and_multi_at_urls():
    s1 = redact_secrets("database password=synthetic secret with spaces")
    assert "synthetic secret with spaces" not in s1
    s2 = redact_secrets("dsn=postgresql://user:p@ss@word@127.0.0.1:5433/db")
    assert "p@ss@word" not in s2
    d = redact_data({"token": 987654, "nested": {"api_key": 112233}})
    assert d["token"] == "***"
    assert d["nested"]["api_key"] == "***"


# 9. Readiness report validation & integrity audit battery/split failure propagation
def test_fix9_readiness_and_integrity_audit_failures(tmp_path: Path):
    cfg = _setup_workspace(tmp_path, "v2")
    rep_p = tmp_path / "r.json"
    rep_p.write_text(json.dumps({"dataset_version": "v2"}), encoding="utf-8")
    missing, malformed, stale, mismatched = [], [], [], []
    _load_report_json(
        rep_p, "r.json", missing, malformed, stale, mismatched,
        expected_version="v2", run_started_at="2026-01-01T00:00:00Z", expected_run_id="run_1", required_fields=("outputs",),
    )
    assert "r.json" in malformed
    assert "r.json" not in stale  # early return on missing required_fields

    # Missing generated_at & mismatched run_id
    rep_p.write_text(json.dumps({"dataset_version": "v2", "outputs": []}), encoding="utf-8")
    _load_report_json(
        rep_p, "r.json", missing, malformed, stale, mismatched,
        expected_version="v2", run_started_at="2026-01-01T00:00:00Z", expected_run_id="run_1", required_fields=("outputs",),
    )
    assert "r.json" in stale

    # Integrity audit marks failed when battery gap check fails
    SQLiteDatasetRegistry(cfg.registry_db)
    with (
        patch("data_platform.reporting.integrity_audit._check_registry", return_value={"status": "passed"}),
        patch("data_platform.reporting.integrity_audit.validate_gold_table_keys", return_value={"status": "passed", "duplicate_keys": 0}),
        patch("data_platform.reporting.integrity_audit._check_battery_published_gaps", return_value={"status": "failed", "cross_gap_lags_count": 5}),
        patch("data_platform.reporting.integrity_audit._check_model_ready_leakage", return_value=[]),
    ):
        audit = run_integrity_audit(project_root=tmp_path, dataset_version="v2")
    assert audit["overall_status"] == "failed"


# 10. v3 config readiness check (without executing v3 generation)
def test_fix10_v3_config_isolation_ready(tmp_path: Path):
    cfg_v3 = _setup_workspace(tmp_path, "v3")
    assert cfg_v3.dataset_version == "v3"
    assert "versions/v3/silver" in cfg_v3.silver_dir.as_posix()
    assert "versions/v3/gold" in cfg_v3.gold_dir.as_posix()
    assert "versions/v3/features" in cfg_v3.features_dir.as_posix()
    assert "versions/v3/model_ready" in cfg_v3.model_ready_dir.as_posix()
    assert "versions/v3/quarantine" in cfg_v3.quarantine_dir.as_posix()
