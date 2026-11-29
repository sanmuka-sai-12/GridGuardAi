"""Targeted regression tests for Phase 5 external review findings (CR-001 through CR-013)."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from data_platform.config import _versioned_rel, load_pipeline_config
from data_platform.discovery.scanner import SourceFileRecord
from data_platform.feature_engineering.feature_builder import (
    add_gap_aware_lags,
    build_all_features,
    build_demand_features,
)
from data_platform.ingestion.runner import IngestionResult, run_milestone2
from data_platform.logging_utils import get_logger, redact_secrets
from data_platform.model_preparation.model_prep import (
    TASK_SPECS,
    _is_forecast_issue_time_safe_col,
    _prepare_single_task,
    run_milestone10,
)
from data_platform.orchestration.pipeline_runner import run_full_pipeline
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry
from data_platform.reporting.observability import _load_report_json, run_reporting
from data_platform.transformations.gold_builder import _build_gold_demand
from data_platform.transformations.silver_builder import StandardizationContext, _build_battery_silver


REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_minimal_config(tmp_path: Path, dataset_version: str = "v2"):
    shutil.copytree(REPO_ROOT / "config", tmp_path / "config", dirs_exist_ok=True)
    for d in ("raw", "bronze", "cleaned", "silver", "gold", "features", "model_ready", "quality_reports", "quarantine", "logs", "metadata"):
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    return load_pipeline_config(project_root=tmp_path, dataset_version=dataset_version)


# ---------------------------------------------------------------------------
# CR-001: Version isolation in pipeline_runner
# ---------------------------------------------------------------------------
def test_cr001_v2_rejects_unsupported_legacy_stages(tmp_path: Path):
    _make_minimal_config(tmp_path, "v2")
    with pytest.raises(ValueError, match="read-only upstream inputs in v2"):
        run_full_pipeline(project_root=tmp_path, stages=["ingestion"], dataset_version="v2")

    with pytest.raises(ValueError, match="read-only upstream inputs in v2"):
        run_full_pipeline(project_root=tmp_path, stages=["cleaning"], dataset_version="v2")


# ---------------------------------------------------------------------------
# CR-002: Causal weather interval-end alignment + allowlist + anomaly leakage
# ---------------------------------------------------------------------------
def test_cr002_causal_weather_interval_end_alignment_and_allowlist(tmp_path: Path):
    cfg = _make_minimal_config(tmp_path, "v2")
    (cfg.gold_dir / "demand").mkdir(parents=True, exist_ok=True)
    (cfg.gold_dir / "weather").mkdir(parents=True, exist_ok=True)

    # Demand hourly at 10:00, 11:00, 12:00 IST
    ts_list = pd.to_datetime(["2024-01-01 10:00:00", "2024-01-01 11:00:00", "2024-01-01 12:00:00"])
    demand_df = pd.DataFrame({
        "timestamp_hour": ts_list,
        "ts_ist": [t.tz_localize("Asia/Kolkata") for t in ts_list],
        "demand_mw": [100.0, 110.0, 120.0],
    })
    pq.write_table(pa.Table.from_pandas(demand_df, preserve_index=False), cfg.gold_dir / "demand" / "india_demand_hourly.parquet")

    # Weather hourly: interval [10:00, 11:00) has temp=20.0 (available at 11:00);
    # interval [11:00, 12:00) has temp=30.0 (available at 12:00);
    # interval [12:00, 13:00) has temp=99.0 (must NEVER appear at 12:00!).
    weather_df = pd.DataFrame({
        "timestamp": ts_list,
        "ts_ist": [t.tz_localize("Asia/Kolkata") for t in ts_list],
        "temperature_2m_c": [20.0, 30.0, 99.0],
        "specific_humidity_g_kg": [10.0, 11.0, 12.0],
        "solar_irradiance_wh_m2": [100.0, 200.0, 999.0],
        "wind_speed_10m_ms": [2.0, 3.0, 9.0],
    })
    pq.write_table(pa.Table.from_pandas(weather_df, preserve_index=False), cfg.gold_dir / "weather" / "india_weather_hourly.parquet")

    con = duckdb.connect(":memory:")
    lineage: list[dict] = []
    build_demand_features(con, cfg, lineage, pipeline_run_id="run_test_cr002")
    con.close()

    out = pq.read_table(cfg.features_dir / "demand_hourly_features.parquet").to_pandas()
    # At 10:00, no prior weather interval ended <= 10:00 -> NaN
    assert pd.isna(out.loc[0, "temperature_2m_c"])
    # At 11:00, interval [10:00, 11:00) ended -> temp=20.0
    assert out.loc[1, "temperature_2m_c"] == pytest.approx(20.0)
    # At 12:00, interval [11:00, 12:00) ended -> temp=30.0 (never 99.0 from [12:00, 13:00))
    assert out.loc[2, "temperature_2m_c"] == pytest.approx(30.0)
    assert out.loc[2, "pipeline_run_id"] == "run_test_cr002"

    # Allowlist excludes contemporaneous weather & derived degree-day columns, keeps lags/calendar
    assert _is_forecast_issue_time_safe_col("temperature_2m_lag_1h") is True
    assert _is_forecast_issue_time_safe_col("hour") is True
    assert _is_forecast_issue_time_safe_col("temperature_2m_c") is False
    assert _is_forecast_issue_time_safe_col("cooling_degree_c") is False
    assert _is_forecast_issue_time_safe_col("pv_cell_temp_c") is False


def test_cr002_anomaly_detection_excludes_quality_and_outlier_flags(tmp_path: Path):
    cfg = _make_minimal_config(tmp_path, "v2")
    cfg.features_dir.mkdir(parents=True, exist_ok=True)
    n = 30
    ts = pd.date_range("2024-01-01 00:00:00", periods=n, freq="1min")
    df = pd.DataFrame({
        "timestamp": ts,
        "state_of_charge_pct": np.linspace(50.0, 60.0, n),
        "battery_power_kw": np.ones(n) * 2.0,
        "load_power_kw": np.ones(n) * 3.0,
        "pv_power_kw": np.ones(n) * 1.0,
        "remaining_energy_kwh": np.ones(n) * 15.0,
        "soc_lag_1": np.linspace(49.5, 59.5, n),
        "load_lag_1": np.ones(n) * 3.0,
        "pv_lag_1": np.ones(n) * 1.0,
        "net_load_rolling_12": np.ones(n) * 2.0,
        "quality_flag": ["clean"] * (n - 2) + ["quarantined", "physical_violation"],
        "outlier_flag": [""] * (n - 2) + ["soc_jump", ""],
        "is_business_key_duplicate": [0] * n,
        "missing_fields_count": [0] * n,
        "is_anomalous": [0] * (n - 2) + [1, 1],
    })
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), cfg.features_dir / "battery_features.parquet")

    anom_spec = next(s for s in TASK_SPECS if s.task_name == "anomaly_detection")
    res = _prepare_single_task(anom_spec, cfg, "2026-01-01T00:00:00Z", pipeline_run_id="run_anom")
    assert res is not None
    for forbidden in ("quality_flag", "outlier_flag", "is_business_key_duplicate", "missing_fields_count"):
        assert forbidden not in res["feature_columns"]


# ---------------------------------------------------------------------------
# CR-003 & CR-013: Safe log redaction and handler switching
# ---------------------------------------------------------------------------
def test_cr003_and_cr013_logging_redaction_and_handler_switch(tmp_path: Path, capsys):
    pw = "s3cr3t pass!"
    v1_log = tmp_path / "v1.log"
    v2_log = tmp_path / "v2.log"

    logger = get_logger("gridguard.test_cr003", log_file=v1_log)
    # Must never raise TypeError on %-formatting
    logger.info("database password=%s", pw)
    logger.info("credentials=%s", {"password": pw, "user": "alice"})
    logger.info("dsn=postgresql://user:%s@localhost:5433/db", "p@ss:w0rd%20")
    try:
        raise RuntimeError(f"failed with password='{pw}' and postgresql://u:mypass@localhost:5433/db")
    except RuntimeError:
        logger.exception("boom")

    v1_text = v1_log.read_text(encoding="utf-8")
    assert pw not in v1_text
    assert "p@ss:w0rd%20" not in v1_text
    assert "mypass" not in v1_text
    assert "***" in v1_text

    captured = capsys.readouterr().out
    assert pw not in captured

    # Quoted password with spaces + malformed URL
    redacted = redact_secrets("password='my secret pass' url=postgresql://u:pw@[bad")
    assert "my secret pass" not in redacted
    assert "pw" not in redacted

    # CR-013: switching log_file on same logger name detaches old FileHandler
    logger2 = get_logger("gridguard.test_cr003", log_file=v2_log)
    assert logger2 is logger
    logger2.info("v2_only_marker")
    assert "v2_only_marker" in v2_log.read_text(encoding="utf-8")
    assert "v2_only_marker" not in v1_log.read_text(encoding="utf-8")

    # Cleanup handlers
    for h in list(logger.handlers):
        logger.removeHandler(h)
        if isinstance(h, logging.FileHandler):
            h.close()


# ---------------------------------------------------------------------------
# CR-004: effective_stage_sync is always bool (False for v2 default)
# ---------------------------------------------------------------------------
def test_cr004_v2_stage_sync_is_bool_false(tmp_path: Path):
    _make_minimal_config(tmp_path, "v2")
    observed_sync: list[object] = []

    def fake_run_reporting(**kwargs):
        return {
            "data_pipeline_validated": True,
            "pipeline_run_id": kwargs.get("pipeline_run_id"),
            "dataset_version": kwargs.get("dataset_version"),
        }

    def fake_silver(**kw):
        observed_sync.append(kw.get("sync_postgres"))
        return {"ok": True}

    with patch("data_platform.reporting.observability.run_reporting", side_effect=fake_run_reporting):
        res = run_full_pipeline(
            project_root=tmp_path,
            stages=["silver", "reporting"],
            dataset_version="v2",
            stage_overrides={"silver": fake_silver},
        )
    assert observed_sync == [False]
    assert type(observed_sync[0]) is bool


# ---------------------------------------------------------------------------
# CR-005: Read-only SQLite registry never modifies file hash/mtime
# ---------------------------------------------------------------------------
def test_cr005_readonly_sqlite_registry_is_immutable(tmp_path: Path):
    db_path = tmp_path / "registry.db"
    SQLiteDatasetRegistry(db_path)
    before_bytes = db_path.read_bytes()
    before_sha = hashlib.sha256(before_bytes).hexdigest()

    ro = SQLiteDatasetRegistry(db_path, read_only=True)
    assert ro.count_source_files() == 0
    with pytest.raises(Exception):
        ro.mark_source_inactive("sf1")
    after_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
    assert after_sha == before_sha


# ---------------------------------------------------------------------------
# CR-006: Atomic staged ingestion + collision/checksum guard
# ---------------------------------------------------------------------------
def test_cr006_atomic_staged_ingestion_and_collision_guard(tmp_path: Path):
    cfg = _make_minimal_config(tmp_path, "v1")
    raw_dir = tmp_path / "data" / "raw" / "src"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_f = raw_dir / "dummy.csv"
    raw_f.write_text("a\n1\n", encoding="utf-8")

    # Pre-existing valid bronze file
    existing = cfg.bronze_dir / "src" / "keep.parquet"
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_bytes(b"valid-prior-bronze")

    class MutatingConnector:
        def __init__(self, config, logger=None):
            self.config = config
            self.logger = logger

        def ingest(self, rec):
            out = self.config.bronze_dir / "src" / "keep.parquet"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"corrupt-new-bronze")
            # Simulate source file modification during ingestion
            raw_f.write_text("a\n999\n", encoding="utf-8")
            return [
                IngestionResult(
                    dataset_id=rec.dataset_id,
                    source_file_id=rec.source_file_id,
                    source_path=rec.relative_path,
                    file_hash=rec.sha256,
                    ingestion_timestamp="2026-01-01T00:00:00Z",
                    source_format="csv",
                    detected_encoding="utf-8",
                    detected_delimiter=",",
                    sheet_name="",
                    row_count=1,
                    column_count=1,
                    ingestion_status="ingested",
                    duration_seconds=0.01,
                    bronze_output_path="data/bronze/src/keep.parquet",
                )
            ]

    rec = SourceFileRecord(
        source_file_id="sf1",
        dataset_id="d1",
        dataset_family="demand",
        relative_path="data/raw/src/dummy.csv",
        file_name="dummy.csv",
        extension=".csv",
        file_size_bytes=raw_f.stat().st_size,
        modified_time="2026-01-01T00:00:00Z",
        sha256=hashlib.sha256(raw_f.read_bytes()).hexdigest(),
        source_format="csv",
        classification_status="classified",
        is_duplicate_content=False,
        duplicate_group_id="",
        ingestion_status="pending",
        discovery_time="2026-01-01T00:00:00Z",
    )

    with (
        patch("data_platform.ingestion.runner.discover_sources", return_value=([rec], {})),
        patch("data_platform.ingestion.runner.write_discovery_outputs"),
        patch("data_platform.ingestion.runner.select_connector", return_value=MutatingConnector(cfg)),
    ):
        summary = run_milestone2(project_root=tmp_path, sync_postgres=False)

    assert summary["files_failed"] == 1
    assert existing.read_bytes() == b"valid-prior-bronze"


# ---------------------------------------------------------------------------
# CR-007: Gap-aware complete rolling windows
# ---------------------------------------------------------------------------
def test_cr007_complete_rolling_windows_never_cross_gaps():
    df = pd.DataFrame({
        "ts": pd.to_datetime([
            "2024-01-01 00:00:00",
            "2024-01-01 01:00:00",
            "2024-01-01 02:00:00",
            "2024-01-01 05:00:00",  # 3h gap
            "2024-01-01 06:00:00",
            "2024-01-01 07:00:00",
        ]),
        "val": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0],
    })
    out = add_gap_aware_lags(
        df,
        timestamp_col="ts",
        expected_freq_seconds=3600,
        lags=(("val_lag_1", "val", 1),),
        rolling_means=(("val_roll_2", "val", 2),),
        complete_windows=True,
    )
    # Row 0,1 lack 2 full prior contiguous observations -> NaN; row 2 has (10,20)->15
    assert pd.isna(out.loc[0, "val_roll_2"])
    assert pd.isna(out.loc[1, "val_roll_2"])
    assert out.loc[2, "val_roll_2"] == pytest.approx(15.0)
    # Post-gap row 3 (05:00) & row 4 (06:00) lack 2 contiguous prior obs -> NaN; row 5 has (40,50)->45
    assert pd.isna(out.loc[3, "val_roll_2"])
    assert pd.isna(out.loc[4, "val_roll_2"])
    assert out.loc[5, "val_roll_2"] == pytest.approx(45.0)


# ---------------------------------------------------------------------------
# CR-008: Global cross-file battery continuity
# ---------------------------------------------------------------------------
def test_cr008_battery_cross_file_continuity_and_duplicates(tmp_path: Path):
    cfg = _make_minimal_config(tmp_path, "v2")
    bdir = cfg.cleaned_dir / "battery"
    bdir.mkdir(parents=True, exist_ok=True)
    f1 = bdir / "2024-01-01.parquet"
    f2 = bdir / "2024-01-02.parquet"
    f3 = bdir / "2024-01-04.parquet"  # skipped 2024-01-03 -> gap

    def _write_bat(path: Path, times: list[str]):
        df = pd.DataFrame({
            "timestamp": pd.to_datetime(times),
            "state_of_charge_pct": [50.0] * len(times),
            "battery_power_kw": [1.0] * len(times),
            "load_power_kw": [2.0] * len(times),
            "pv_power_kw": [1.0] * len(times),
            "ess_max_kwh": [30.72] * len(times),
            "quality_flag": ["clean"] * len(times),
        })
        pq.write_table(pa.Table.from_pandas(df, preserve_index=False), path)

    _write_bat(f1, ["2024-01-01 23:59:00"])
    _write_bat(f2, ["2024-01-02 00:00:00", "2024-01-02 00:00:00"])  # contiguous + duplicate
    _write_bat(f3, ["2024-01-04 00:00:00"])  # gap

    ctx = StandardizationContext(standard_units={}, conversions={}, column_mappings={}, state_aliases={})
    records = [
        {"dataset_id": "battery_telemetry", "bronze_output_path": f"data/bronze/battery/{f.name}", "file_name": f.name, "relative_path": f"data/raw/battery/{f.name}"}
        for f in (f1, f2, f3)
    ]
    lineage: list[dict] = []
    _build_battery_silver(cfg, ctx, records, lineage)

    out = pq.read_table(cfg.silver_dir / "india" / "battery" / "battery_observations.parquet").to_pandas()
    assert len(out) == 4
    assert int(out.loc[0, "segment_id"]) == 1
    assert int(out.loc[1, "segment_id"]) == 1  # preserved across midnight boundary!
    assert int(out.loc[1, "gap_flag"]) == 0
    assert int(out.loc[2, "gap_flag"]) == 1  # duplicate timestamp flagged
    assert pd.isna(out.loc[2, "true_delta_ess_kwh"])
    assert int(out.loc[3, "segment_id"]) > int(out.loc[1, "segment_id"])
    assert int(out.loc[3, "gap_flag"]) == 1


# ---------------------------------------------------------------------------
# CR-009: Gold daily demand quarantines conflicting dates from BOTH sources
# ---------------------------------------------------------------------------
def test_cr009_gold_demand_quarantines_conflicts_from_both_sources(tmp_path: Path):
    cfg = _make_minimal_config(tmp_path, "v2")
    sdir = cfg.silver_dir / "india" / "demand"
    sdir.mkdir(parents=True, exist_ok=True)

    dd = pd.DataFrame({
        "date": ["2024-01-01", "2024-01-01", "2024-01-02"],
        "total": [100.0, 105.0, 200.0],
        "total_mwh": [100000.0, 105000.0, 200000.0],
        "telangana": [10.0, 10.5, 20.0],
        "quality_flag": ["clean", "clean", "clean"],
    })
    dp = pd.DataFrame({
        "date": ["2024-01-03", "2024-01-03"],
        "total": [3000.0, 3100.0],
        "telangana": [300.0, 310.0],
    })
    pq.write_table(pa.Table.from_pandas(dd, preserve_index=False), sdir / "daily_demand.parquet")
    pq.write_table(pa.Table.from_pandas(dp, preserve_index=False), sdir / "daily_peak.parquet")

    con = duckdb.connect(":memory:")
    lineage: list[dict] = []
    pg_summaries: list[dict] = []
    _build_gold_demand(con, cfg, "2026-01-01T00:00:00Z", lineage, pg_summaries)
    con.close()

    conflicts = pq.read_table(cfg.quarantine_dir / "gold_demand_daily_conflicts.parquet").to_pandas()
    assert set(conflicts["source_table"]) == {"daily_demand", "daily_peak"}
    assert "conflicting_duplicate_date" in set(conflicts["quarantine_reason"])

    gold_dd = pq.read_table(cfg.gold_dir / "demand" / "india_demand_daily.parquet").to_pandas()
    assert gold_dd["date"].is_unique


# ---------------------------------------------------------------------------
# CR-010: pipeline_run_id & dataset_version propagated and excluded from features
# ---------------------------------------------------------------------------
def test_cr010_pipeline_run_id_propagation(tmp_path: Path):
    cfg = _make_minimal_config(tmp_path, "v2")
    (cfg.gold_dir / "grid").mkdir(parents=True, exist_ok=True)
    sb = pd.DataFrame({
        "subnet": ["LV1"],
        "voltage_level": [0.4],
        "bus_count": [10],
        "load_count": [5],
        "total_load_mw": [1.0],
        "res_count": [2],
        "total_res_mw": [0.5],
        "storage_count": [1],
        "total_storage_mwh": [0.2],
        "benchmark_origin": ["SimBench_German_Benchmark"],
    })
    pq.write_table(pa.Table.from_pandas(sb, preserve_index=False), cfg.gold_dir / "grid" / "simbench_network_summary.parquet")

    res = run_milestone10(project_root=tmp_path, dataset_version="v2", pipeline_run_id="run_cr010")
    assert res["pipeline_run_id"] == "run_cr010"
    assert res["dataset_version"] == "v2"
    rep = json.loads(cfg.model_ready_report_json.read_text(encoding="utf-8"))
    assert rep["pipeline_run_id"] == "run_cr010"
    assert rep["dataset_version"] == "v2"


# ---------------------------------------------------------------------------
# CR-011: Stale/mismatched reports rejected; reporting failure invalidates gate
# ---------------------------------------------------------------------------
def test_cr011_reporting_rejects_stale_mismatched_and_invalidates_on_error(tmp_path: Path):
    cfg = _make_minimal_config(tmp_path, "v2")
    cfg.ingestion_report_json.parent.mkdir(parents=True, exist_ok=True)
    cfg.master_quality_report_json.parent.mkdir(parents=True, exist_ok=True)
    stale_payload = {"pipeline_run_id": "old_run", "dataset_version": "v1", "generated_at": "2020-01-01T00:00:00Z"}
    cfg.ingestion_report_json.write_text(json.dumps(stale_payload), encoding="utf-8")
    cfg.master_quality_report_json.write_text(json.dumps({"data_pipeline_validated": True}), encoding="utf-8")

    missing, malformed, stale, mismatched = [], [], [], []
    _load_report_json(
        cfg.ingestion_report_json,
        "ingestion_report.json",
        missing,
        malformed,
        stale,
        mismatched,
        expected_version="v2",
        run_started_at="2026-01-01T00:00:00Z",
    )
    assert "ingestion_report.json" in stale
    assert "ingestion_report.json" in mismatched

    rep = run_reporting(project_root=tmp_path, dataset_version="v2")
    assert rep["data_pipeline_validated"] is False

    # Reporting exception during pipeline_runner overwrites prior validated=True report
    with patch("data_platform.orchestration.pipeline_runner.generate_master_reports", side_effect=RuntimeError("reporting crashed")):
        res = run_full_pipeline(
            project_root=tmp_path,
            stages=["silver", "reporting"],
            dataset_version="v2",
            stage_overrides={"silver": lambda **kw: {"ok": True}},
        )
    assert res["status"] == "failed"
    persisted = json.loads(cfg.master_quality_report_json.read_text(encoding="utf-8"))
    assert persisted["data_pipeline_validated"] is False


# ---------------------------------------------------------------------------
# CR-012: Path traversal rejection in _versioned_rel
# ---------------------------------------------------------------------------
def test_cr012_versioned_rel_rejects_traversal():
    assert _versioned_rel("data/silver", "v2") == "data/versions/v2/silver"
    with pytest.raises(ValueError):
        _versioned_rel("data/../../silver", "v2")
    with pytest.raises(ValueError):
        _versioned_rel("/etc/passwd", "v2")
    with pytest.raises(ValueError):
        _versioned_rel("data/silver/../../escape", "v2")
