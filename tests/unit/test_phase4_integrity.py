"""Phase 4 regression tests for ingestion integrity, quality, Gold keys, gaps, leakage, and geo/tz."""

from __future__ import annotations

from pathlib import Path
import shutil

import duckdb
import pandas as pd
import pytest

from data_platform.cleaning.engine import run_milestone5
from data_platform.config import load_pipeline_config
from data_platform.feature_engineering.feature_builder import add_gap_aware_lags
from data_platform.ingestion.base import atomic_output_path, ensure_within_directory
from data_platform.ingestion.runner import run_milestone2
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry
from data_platform.reporting.integrity_audit import run_integrity_audit
from data_platform.run_discovery import run_milestone1
from data_platform.standardization.timezone_geo import (
    align_intervals_backward_asof,
    normalize_timestamp_to_utc,
    validate_geographic_join,
    validate_gold_table_keys,
)


def _setup_workspace(tmp_path: Path) -> Path:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    raw_dir = tmp_path / "data" / "raw" / "demand"
    raw_dir.mkdir(parents=True, exist_ok=True)
    return raw_dir


def test_ing001_changed_added_missing_bronze_and_idempotency(tmp_path: Path) -> None:
    raw_dir = _setup_workspace(tmp_path)
    f1 = raw_dir / "d1.csv"
    f1.write_text("Date,Val\n2024-01-01,10\n", encoding="utf-8")

    run_milestone1(project_root=tmp_path, sync_postgres=False)
    r1 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r1["files_processed"] == 1
    assert r1["files_skipped"] == 0

    # 1. Idempotent skip
    r2 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r2["files_skipped"] == 1
    assert r2["files_processed"] == 0

    # 2. Changed source file detected directly by run_milestone2 without re-running discovery
    f1.write_text("Date,Val\n2024-01-01,99\n2024-01-02,100\n", encoding="utf-8")
    r3 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r3["files_processed"] == 1
    assert r3["total_rows_ingested"] == 2

    # 3. Newly added source file detected directly by run_milestone2
    f2 = raw_dir / "d2.csv"
    f2.write_text("Date,Val\n2024-01-03,55\n", encoding="utf-8")
    r4 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r4["files_processed"] == 1
    assert r4["files_skipped"] == 1

    # 4. Missing Bronze output recovery
    bronze_d1 = tmp_path / "data" / "bronze" / "india" / "demand" / "d1.parquet"
    bronze_d1.unlink()
    r5 = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r5["files_processed"] == 1
    assert bronze_d1.exists()


def test_ing002_deleted_reappearing_and_unavailable_source_root(tmp_path: Path) -> None:
    raw_dir = _setup_workspace(tmp_path)
    f1 = raw_dir / "d1.csv"
    f1.write_text("Date,Val\n2024-01-01,10\n", encoding="utf-8")

    run_milestone1(project_root=tmp_path, sync_postgres=False)
    run_milestone2(project_root=tmp_path, sync_postgres=False)

    # Delete f1 while data/raw exists -> marked inactive, historical record preserved, excluded from active fetch
    f1.unlink()
    r_del = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r_del["inactive_sources_count"] == 1
    assert len(r_del["stale_derived_outputs"]) == 1

    reg = SQLiteDatasetRegistry(tmp_path / "metadata" / "dataset_registry.db")
    assert len(reg.fetch_all_source_files()) == 1
    assert len(reg.fetch_ingested_records(active_only=True)) == 0

    # Simulate legacy read-only DB missing is_active column -> read_only fetch must still succeed
    legacy_db = tmp_path / "metadata" / "legacy_registry.db"
    import sqlite3
    with sqlite3.connect(legacy_db) as lc:
        lc.execute("CREATE TABLE source_files (source_file_id INTEGER PRIMARY KEY, dataset_id TEXT, relative_path TEXT, file_name TEXT, sha256 TEXT, dataset_family TEXT)")
        lc.execute("CREATE TABLE ingestion_records (id INTEGER PRIMARY KEY, source_file_id INTEGER, dataset_id TEXT, file_hash TEXT, sheet_name TEXT, source_format TEXT, row_count INTEGER, column_count INTEGER, bronze_output_path TEXT, metadata_output_path TEXT, ingestion_status TEXT)")
        lc.execute("INSERT INTO source_files VALUES (1, 'd', 'r.csv', 'r.csv', 'abc', 'demand')")
        lc.execute("INSERT INTO ingestion_records VALUES (1, 1, 'd', 'abc', NULL, 'csv', 1, 1, 'b.parquet', 'm.json', 'ingested')")
    ro_reg = SQLiteDatasetRegistry(legacy_db, read_only=True)
    assert len(ro_reg.fetch_ingested_records(active_only=True)) == 1

    # Reappearing file -> reactivated and included again
    f1.write_text("Date,Val\n2024-01-01,10\n", encoding="utf-8")
    r_re = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r_re["files_skipped"] == 1
    assert len(reg.fetch_ingested_records(active_only=True)) == 1

    # Unavailable source_root -> not marked inactive
    shutil.rmtree(tmp_path / "data" / "raw")
    r_unavail = run_milestone2(project_root=tmp_path, sync_postgres=False)
    assert r_unavail["unavailable_root_sources_count"] == 1
    assert r_unavail["inactive_sources_count"] == 0


def test_atomic_output_and_path_traversal_guard(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="escapes approved directory"):
        ensure_within_directory(tmp_path / ".." / "outside.csv", tmp_path)

    target = tmp_path / "out.parquet"
    with pytest.raises(RuntimeError, match="simulated crash"):
        with atomic_output_path(target) as tmp_p:
            tmp_p.write_bytes(b"partial")
            raise RuntimeError("simulated crash")
    assert not target.exists()
    assert not list(tmp_path.glob("*.tmp"))


def test_silver_cleaning_sentinels_quarantine_and_flags(tmp_path: Path) -> None:
    raw_dir = _setup_workspace(tmp_path)
    f1 = raw_dir / "corrected_daily_energy_met_MU.csv"
    # Includes a sentinel ("NULL"), an empty date (quarantined), and a valid row
    f1.write_text("Date,Telangana,Total\n2024-01-01,150.0,4000.0\n2024-01-02,NULL,4100.0\n,160.0,4200.0\n", encoding="utf-8")

    run_milestone1(project_root=tmp_path, sync_postgres=False)
    run_milestone2(project_root=tmp_path, sync_postgres=False)
    run_milestone5(project_root=tmp_path, sync_postgres=False)
    import json
    cfg = load_pipeline_config(project_root=tmp_path)
    cln_rep = json.loads(cfg.cleaning_report_json.read_text(encoding="utf-8"))
    assert cln_rep["totals"]["sentinels_normalized"] >= 1
    assert cln_rep["totals"]["rows_quarantined"] >= 1


def test_gold_key_uniqueness_and_null_pk_detection(tmp_path: Path) -> None:
    p = tmp_path / "gold.parquet"
    pd.DataFrame({"date": ["2024-01-01", "2024-01-01", None], "val": [1.0, 2.0, 3.0]}).to_parquet(p, index=False)
    con = duckdb.connect()
    try:
        res = validate_gold_table_keys(con, p, ["date"], ["date", "val"])
    finally:
        con.close()
    assert res["status"] == "failed"
    assert res["duplicate_pk_count"] == 1
    assert res["null_pk_count"] == 1


def test_gap_aware_battery_lags_and_multi_series_boundaries() -> None:
    df = pd.DataFrame({
        "site": ["S1", "S1", "S1", "S2", "S2"],
        "timestamp": [
            "2019-02-13 00:00:00",
            "2019-02-13 00:01:00",
            "2019-02-15 00:00:00",  # 2-day gap
            "2019-02-15 00:00:00",  # new series
            "2019-02-15 00:01:00",
        ],
        "soc": [50.0, 52.0, 80.0, 20.0, 25.0],
    })
    out = add_gap_aware_lags(
        df,
        timestamp_col="timestamp",
        expected_freq_seconds=60,
        lags=(("soc_lag_1", "soc", 1),),
        rolling_means=(("soc_roll_2", "soc", 2),),
        group_col="site",
    )
    assert pd.isna(out.loc[0, "soc_lag_1"])
    assert out.loc[1, "soc_lag_1"] == 50.0
    assert pd.isna(out.loc[2, "soc_lag_1"])  # must NOT leak across 2-day gap
    assert pd.isna(out.loc[3, "soc_lag_1"])  # must NOT leak across S1 -> S2 boundary
    assert out.loc[4, "soc_lag_1"] == 20.0


def test_fractional_timezone_alignment_and_geographic_proxy() -> None:
    ist = normalize_timestamp_to_utc(pd.Series(["2024-01-01 05:30:00"]), source_tz="IST")
    lst = normalize_timestamp_to_utc(pd.Series(["2024-01-01 05:00:00"]), source_tz="NASA_LST_78E")
    assert ist.iloc[0] == lst.iloc[0]  # 30-minute band difference

    with pytest.raises(ValueError, match="Unverified"):
        normalize_timestamp_to_utc(pd.Series(["2024-01-01 00:00:00"]), source_tz="UNKNOWN")

    left = pd.DataFrame({"ts": pd.to_datetime(["2024-01-01 01:00:00", "2024-01-01 02:00:00"])})
    right = pd.DataFrame({"ts": pd.to_datetime(["2024-01-01 01:30:00"]), "wx": [25.0]})
    aligned = align_intervals_backward_asof(left, right, left_ts="ts", right_ts="ts", tolerance_seconds=3600)
    assert pd.isna(aligned.loc[0, "wx"])  # future 01:30 must NOT leak to 01:00
    assert aligned.loc[1, "wx"] == 25.0

    geo = validate_geographic_join("All_India_National", "Hyderabad_Point_0.5x0.625deg")
    assert geo["is_proxy"] is True
    assert geo["status"] == "warning"


def test_integrity_audit_runs_on_empty_temp_root(tmp_path: Path) -> None:
    _setup_workspace(tmp_path)
    rep = run_integrity_audit(project_root=tmp_path)
    assert (tmp_path / "data" / "quality_reports" / "integrity_audit.json").exists()
    assert (tmp_path / "data" / "quality_reports" / "integrity_audit.md").exists()
    assert "code_fixes_implemented" in rep
    assert rep["overall_status"] == "failed"  # missing Gold tables in empty workspace
    assert rep["pending_downstream_migrations"] == []
    assert len(rep["gold_key_validation"]) == 11


def test_integrity_audit_v2_validates_12_gold_tables_and_detects_leaked_lags(tmp_path: Path) -> None:
    from data_platform.model_preparation.model_prep import TASK_SPECS
    from data_platform.reporting.integrity_audit import GOLD_KEY_SPECS

    _setup_workspace(tmp_path)
    rep_v2 = run_integrity_audit(project_root=tmp_path, dataset_version="v2")
    assert len(rep_v2["gold_key_validation"]) == 12
    assert any(g["path"].endswith("demand/telangana_demand_weather_daily.parquet") for g in rep_v2["gold_key_validation"])

    # Populate valid minimal Gold tables & causal Model-Ready splits for v3 -> should produce overall_status == "passed"
    cfg = load_pipeline_config(project_root=tmp_path, dataset_version="v3")
    for spec in GOLD_KEY_SPECS:
        p = cfg.gold_dir / spec["rel_to_gold"]
        p.parent.mkdir(parents=True, exist_ok=True)
        cols = {c: [1] for c in set(spec["pk"]) | set(spec["required"])}
        pd.DataFrame(cols).to_parquet(p, index=False)

    for task in TASK_SPECS:
        tdir = cfg.model_ready_dir / task.task_name
        tdir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({task.timestamp_col: pd.to_datetime(["2024-01-01 00:00:00"]), "x": [1.0]}).to_parquet(tdir / "train.parquet", index=False)
        pd.DataFrame({task.timestamp_col: pd.to_datetime(["2024-01-02 00:00:00"]), "x": [2.0]}).to_parquet(tdir / "val.parquet", index=False)
        pd.DataFrame({task.timestamp_col: pd.to_datetime(["2024-01-03 00:00:00"]), "x": [3.0]}).to_parquet(tdir / "test.parquet", index=False)

    rep_clean = run_integrity_audit(project_root=tmp_path, dataset_version="v3")
    assert rep_clean["overall_status"] == "passed"
    assert rep_clean["pending_downstream_migrations"] == []

    # Simulate a leaked cross-gap lag in battery_features.parquet -> must report pending migration and fail
    cfg.features_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "timestamp": pd.to_datetime(["2024-01-01 00:00:00", "2024-01-01 00:05:00"]),
        "soc_lag_1": [None, 50.0],
    }).to_parquet(cfg.features_dir / "battery_features.parquet", index=False)

    rep_leak = run_integrity_audit(project_root=tmp_path, dataset_version="v3")
    assert rep_leak["battery_published_gap_check"]["published_leaked_lags_across_gaps"] == 1
    assert rep_leak["overall_status"] == "failed"
    assert rep_leak["pending_downstream_migrations"]

