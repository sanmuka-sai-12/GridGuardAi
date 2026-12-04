"""Phase 4.1 regression tests for v1 manifest, v2 isolation, and corrected v2 pipeline."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from data_platform.cleaning.engine import run_milestone5
from data_platform.config import load_pipeline_config
from data_platform.ingestion.runner import run_milestone2
from data_platform.model_preparation.model_prep import run_milestone10
from data_platform.orchestration.pipeline_runner import run_full_pipeline
from data_platform.run_discovery import run_milestone1
from data_platform.transformations.gold_builder import run_milestone9
from data_platform.transformations.silver_builder import run_milestone6_7
from data_platform.versioning import generate_v1_manifest, verify_v1_manifest


def _seed_v1_v2_pilot_workspace(tmp_path: Path) -> list[Path]:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config", tmp_path / "config")
    if (repo_root / "catalog" / "dictionaries").exists():
        shutil.copytree(repo_root / "catalog" / "dictionaries", tmp_path / "catalog" / "dictionaries")

    raw = tmp_path / "data" / "raw"
    (raw / "demand").mkdir(parents=True)
    (raw / "india" / "weather" / "temperature").mkdir(parents=True)
    (raw / "india" / "weather" / "humidity").mkdir(parents=True)
    (raw / "india" / "weather" / "solar").mkdir(parents=True)
    (raw / "india" / "weather" / "wind").mkdir(parents=True)
    (raw / "india" / "weather" / "wind" / "turbine_specs").mkdir(parents=True)
    pd.DataFrame({"wind_speed_m_s": [3.0, 6.0, 12.0, 25.0], "power_kw": [0.0, 800.0, 3400.0, 3400.0]}).to_csv(
        raw / "india" / "weather" / "wind" / "turbine_specs" / "IEA_Reference_3.4MW_130.csv", index=False
    )
    (raw / "india" / "battery_reference" / "sub").mkdir(parents=True)
    (raw / "india" / "diesel_reference").mkdir(parents=True)

    # Daily demand with 1 exact duplicate and 1 conflicting duplicate date
    pd.DataFrame({
        "Date": ["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02", "2024-01-03"],
        "Telangana": [150.0, 150.0, 160.0, 175.0, 165.0],
        "Total": [4000.0, 4000.0, 4100.0, 4200.0, 4150.0],
    }).to_csv(raw / "demand" / "corrected_daily_energy_met_MU.csv", index=False)

    pd.DataFrame({
        "Date": ["2024-01-01", "2024-01-02", "2024-01-03"],
        "Telangana": [8000.0, 8100.0, 8200.0],
        "Total": [180000.0, 181000.0, 182000.0],
    }).to_csv(raw / "demand" / "corrected_peak_met_MW.csv", index=False)

    # ERA5 Telangana weather
    pd.DataFrame({
        "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
        "2m_temperature_mean": [298.15, 299.15, 300.15],
        "surface_solar_radiation_downwards_mean": [720000.0, 720000.0, 720000.0],
        "10m_u_component_of_wind_mean": [3.0, 3.0, 3.0],
        "10m_v_component_of_wind_mean": [4.0, 4.0, 4.0],
        "total_cloud_cover_mean": [0.2, 0.3, 0.4],
        "utci_mean": [298.0, 299.0, 300.0],
    }).to_csv(raw / "india" / "weather" / "telangana.csv", index=False)

    # NASA POWER hourly weather (with -BEGIN HEADER- ... in LST)
    hrs = pd.date_range("2024-01-01 00:00:00", periods=48, freq="h")
    header = "-BEGIN HEADER-\nNASA/POWER Source Native Resolution Hourly Data\nDates (month/day/year): 01/01/2024 through 01/02/2024 in LST\n-END HEADER-\n"
    for folder, fname, col, vals in (
        ("temperature", "Temperature.csv", "T2M", np.linspace(18.0, 30.0, 48)),
        ("humidity", "Humidity.csv", "QV2M", [10.0] * 48),
        ("solar", "Solar_radiation.csv", "ALLSKY_SFC_SW_DWN", [500.0 if 6 <= h.hour <= 17 else 0.0 for h in hrs]),
        ("wind", "wind.csv", "WS10M", [4.0] * 48),
    ):
        df_w = pd.DataFrame({"YEAR": hrs.year, "MO": hrs.month, "DY": hrs.day, "HR": hrs.hour, col: vals})
        (raw / "india" / "weather" / folder / fname).write_text(header + df_w.to_csv(index=False), encoding="utf-8")

    # NLDC hourly workbook (Sheet1) matching 48 hours
    xlsx_path = raw / "demand" / "Electricity Demand, Solar and Wind Generation Data" / "nldc_2024.xlsx"
    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    df_nldc = pd.DataFrame({
        "Time": hrs.strftime("%Y-%m-%d %H:%M:%S"),
        "NLDC_DEMAND|P": np.linspace(170000.0, 190000.0, 48),
        "ALL_IND_SOLAR|P": [-25.0 if h.hour == 0 else (20000.0 if 6 <= h.hour <= 17 else 0.0) for h in hrs],
        "Solar": [20000.0 if 6 <= h.hour <= 17 else 0.0 for h in hrs],
        "ALL_INDIA_WIND|P": [5000.0] * 48,
        "Total": np.linspace(175000.0, 195000.0, 48),
    })
    df_nldc.to_excel(xlsx_path, sheet_name="Sheet1", index=False)

    # Battery 1-minute data with a 1-day gap between day 1 and day 3
    ts1 = pd.date_range("2019-02-13 00:00:00", periods=10, freq="1min")
    ts2 = pd.date_range("2019-02-15 00:00:00", periods=10, freq="1min")
    ts_all = ts1.append(ts2)
    pd.DataFrame({
        "TIME": ts_all.strftime("%Y-%m-%d %H:%M:%S"),
        "P_PV": [2.0] * 20,
        "LOAD": [1.5] * 20,
        "P_BAT": [0.5] * 20,
        "P_GRID": [0.0] * 20,
        "SOC_REAL": np.linspace(50.0, 60.0, 20),
        "ESS_MAX": [30.72] * 20,
        "DOD(%)": np.linspace(50.0, 40.0, 20),
    }).to_csv(raw / "india" / "battery_reference" / "sub" / "20190213.csv", index=False)

    # Diesel daily with empty & 'S' prediction_flag
    pd.DataFrame({
        "state": ["Telangana", "Telangana"],
        "date": ["2024-01-01", "2024-01-02"],
        "plant_name": ["P1", "P1"],
        "unit": ["U1", "U1"],
        "type": ["THER (DG)", "THER (DG)"],
        "fiscal_year": ["2023-24", "2023-24"],
        "actual_GWh": [0.1, 0.05],
        "net_generation": [0.09, 0.04],
        "outage_flag": ["0", "0"],
        "emissions_tons": [50.0, 25.0],
        "prediction_flag": ["", "S"],
    }).to_csv(raw / "india" / "diesel_reference" / "CHETNA_Power_Plants_daily.csv", index=False)

    return [p for p in raw.rglob("*") if p.is_file()]


def test_v1_v2_config_isolation_and_manifest_verification(tmp_path: Path) -> None:
    raw_files = _seed_v1_v2_pilot_workspace(tmp_path)
    raw_hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in raw_files}

    cfg_v1 = load_pipeline_config(project_root=tmp_path, dataset_version="v1")
    cfg_v2 = load_pipeline_config(project_root=tmp_path, dataset_version="v2")
    assert cfg_v1.silver_dir != cfg_v2.silver_dir
    assert "versions/v2/silver" in cfg_v2.silver_dir.as_posix()
    assert "versions/v2/gold" in cfg_v2.gold_dir.as_posix()
    assert "versions/v2/features" in cfg_v2.features_dir.as_posix()
    assert "versions/v2/model_ready" in cfg_v2.model_ready_dir.as_posix()
    assert cfg_v1.bronze_dir == cfg_v2.bronze_dir

    # Run v1 ingestion + cleaning + silver/gold/model_prep, then freeze v1 manifest
    run_milestone1(project_root=tmp_path, sync_postgres=False)
    run_milestone2(project_root=tmp_path, sync_postgres=False)
    run_milestone5(project_root=tmp_path, sync_postgres=False)
    run_milestone6_7(project_root=tmp_path, sync_postgres=False, dataset_version="v1")
    run_milestone9(project_root=tmp_path, sync_postgres=False, dataset_version="v1")
    run_milestone10(project_root=tmp_path, sync_postgres=False, dataset_version="v1")

    manifest = generate_v1_manifest(project_root=tmp_path)
    assert manifest["dataset_version"] == "v1"
    assert manifest["artifact_count"] > 0
    v_res = verify_v1_manifest(project_root=tmp_path)
    assert v_res["status"] == "passed"

    # Run v2 pilot from Silver -> Gold -> Features/Model-Ready (isolated)
    run_milestone6_7(project_root=tmp_path, sync_postgres=False, dataset_version="v2")
    run_milestone9(project_root=tmp_path, sync_postgres=False, dataset_version="v2")
    run_milestone10(project_root=tmp_path, sync_postgres=False, dataset_version="v2")

    # Verify v1 hashes and raw files remain 100% untouched!
    assert verify_v1_manifest(project_root=tmp_path)["status"] == "passed"
    for p, h in raw_hashes.items():
        assert hashlib.sha256(p.read_bytes()).hexdigest() == h

    # Verify v2 Silver corrections: NASA ts_utc/ts_ist, Battery segment/stored_energy, Diesel value_origin
    nasa_v2 = pq.read_table(cfg_v2.silver_dir / "india" / "weather" / "nasa_weather_hourly.parquet").to_pandas()
    assert {"ts_utc", "ts_ist", "source_tz", "interval_convention", "dataset_version"}.issubset(nasa_v2.columns)
    assert nasa_v2["source_tz"].iloc[0] == "NASA_LST_78E"

    bat_v2 = pq.read_table(cfg_v2.silver_dir / "india" / "battery" / "battery_observations.parquet").to_pandas()
    assert {"ess_stored_energy_kwh", "true_delta_ess_kwh", "segment_id", "gap_flag"}.issubset(bat_v2.columns)
    assert bat_v2["gap_flag"].sum() >= 1
    assert pd.isna(bat_v2.loc[bat_v2["gap_flag"] == 1, "true_delta_ess_kwh"]).all()

    dsl_v2 = pq.read_table(cfg_v2.silver_dir / "india" / "diesel" / "diesel_daily_generation.parquet").to_pandas()
    assert set(dsl_v2["value_origin"].unique()) == {"unknown", "flagged_source_indicator"}
    assert {"vendor_flag_raw", "is_vendor_flagged", "diesel_quality_status"}.issubset(dsl_v2.columns)
    assert set(dsl_v2["diesel_quality_status"].unique()) == {"unflagged", "vendor_flagged_S"}
    assert dsl_v2["is_vendor_flagged"].sum() == 1

    dsl_gold_v2 = pq.read_table(cfg_v2.gold_dir / "diesel" / "diesel_fleet_daily.parquet").to_pandas()
    assert {"vendor_flag_raw", "is_vendor_flagged", "diesel_quality_status"}.issubset(dsl_gold_v2.columns)
    assert set(dsl_gold_v2["diesel_quality_status"].unique()) == {"unflagged", "vendor_flagged_S"}

    # Verify v2 Gold corrections: zero duplicate dates in india_demand_daily, conflict quarantined, Telangana scope product
    dem_v2 = pq.read_table(cfg_v2.gold_dir / "demand" / "india_demand_daily.parquet").to_pandas()
    assert dem_v2["date"].is_unique
    assert (cfg_v2.quarantine_dir / "gold_demand_daily_conflicts.parquet").exists()
    assert (cfg_v2.quality_reports_dir / "demand_daily_duplicate_resolution.json").exists()
    assert (cfg_v2.gold_dir / "demand" / "telangana_demand_weather_daily.parquet").exists()
    ren_v2 = pq.read_table(cfg_v2.gold_dir / "renewable" / "india_renewable_observations_hourly.parquet").to_pandas()
    assert {"solar_raw_mw", "solar_clean_mw", "solar_quality_flag"}.issubset(ren_v2.columns)
    assert (ren_v2["solar_raw_mw"] < 0).any()
    assert (ren_v2["solar_clean_mw"] >= 0).all()
    assert "scada_negative_clipped" in set(ren_v2["solar_quality_flag"].unique())

    # Verify v2 Feature & Model-Ready corrections: lagged weather present, same-ts weather & metadata excluded from 1h_ahead splits
    dem_feat_v2 = pq.read_table(cfg_v2.features_dir / "demand_hourly_features.parquet").to_pandas()
    assert {"temperature_2m_lag_1h", "weather_spatial_scope", "is_proxy_weather", "dataset_version"}.issubset(dem_feat_v2.columns)
    assert bool(dem_feat_v2["is_proxy_weather"].iloc[0]) is True

    tr_v2 = pq.read_table(cfg_v2.model_ready_dir / "demand_forecasting" / "train.parquet").to_pandas()
    assert "temperature_2m_c" not in tr_v2.columns
    assert "dataset_version" not in tr_v2.columns
    assert "temperature_2m_lag_1h" in tr_v2.columns


def test_v2_pipeline_runner_disables_postgres_by_default(tmp_path: Path) -> None:
    _seed_v1_v2_pilot_workspace(tmp_path)
    from data_platform.reporting.observability import MANDATORY_STAGE_NAMES
    overrides = {s: (lambda **_kw: {"ok": True}) for s in MANDATORY_STAGE_NAMES}
    res = run_full_pipeline(project_root=tmp_path, dataset_version="v2", stage_overrides=overrides)
    assert res["pg_sync_status"] == "skipped"


def test_manifest_content_sha256_tolerates_runtime_run_id_only_and_rejects_data_tamper(tmp_path: Path) -> None:
    from data_platform.versioning import generate_version_manifest, verify_version_manifest

    _seed_v1_v2_pilot_workspace(tmp_path)
    cfg = load_pipeline_config(project_root=tmp_path, dataset_version="v3")
    cfg.features_dir.mkdir(parents=True, exist_ok=True)
    feat_path = cfg.features_dir / "demand_hourly_features.parquet"

    df_a = pd.DataFrame({
        "timestamp_hour": pd.to_datetime(["2024-01-01 00:00:00", "2024-01-01 01:00:00"]),
        "demand_mw": [1000.0, 1100.0],
        "pipeline_run_id": ["run_001", "run_001"],
    })
    df_a.to_parquet(feat_path, index=False)

    m = generate_version_manifest(dataset_version="v3", project_root=tmp_path, overwrite=True)
    assert m["artifacts"][0]["content_sha256"]

    # Rewrite with identical data values and a new pipeline_run_id -> must pass via content_sha256
    df_b = df_a.copy()
    df_b["pipeline_run_id"] = "run_002_different"
    df_b.to_parquet(feat_path, index=False)
    v_same = verify_version_manifest(dataset_version="v3", project_root=tmp_path)
    assert v_same["status"] == "passed"
    assert v_same["content_equivalent_count"] == 1
    assert len(v_same["runtime_metadata_only_diffs"]) == 1

    # Tamper with an actual data column -> must fail strictly
    df_tamper = df_b.copy()
    df_tamper.loc[0, "demand_mw"] = 9999.0
    df_tamper.to_parquet(feat_path, index=False)
    v_bad = verify_version_manifest(dataset_version="v3", project_root=tmp_path)
    assert v_bad["status"] == "failed"
    assert len(v_bad["mismatches"]) == 1
    assert v_bad["mismatches"][0]["relative_path"].endswith("demand_hourly_features.parquet")


def test_v3_1_ess_max_ffill_per_file_night_solar_and_anomaly_label_separation(tmp_path: Path) -> None:
    import pytest

    _seed_v1_v2_pilot_workspace(tmp_path)
    cfg_v31 = load_pipeline_config(project_root=tmp_path, dataset_version="v3.1")
    assert "versions/v3.1/silver" in cfg_v31.silver_dir.as_posix()
    with pytest.raises(ValueError, match="Invalid dataset_version"):
        load_pipeline_config(project_root=tmp_path, dataset_version="v3..1")

    # Seed realistic Battery CSVs: row 0 has ESS_MAX=30.72, remaining rows are NaN, PLUS a file with ALL NaN ESS_MAX
    bat_dir = tmp_path / "data" / "raw" / "india" / "battery_reference" / "sub"
    for f in bat_dir.glob("*.csv"):
        f.unlink()
    ts_d1 = pd.date_range("2019-02-13 00:00:00", periods=5, freq="1min")
    pd.DataFrame({
        "TIME": ts_d1.strftime("%Y-%m-%d %H:%M:%S"),
        "P_PV": [2.0] * 5, "LOAD": [1.5] * 5, "P_BAT": [0.5] * 5, "P_GRID": [0.0] * 5,
        "SOC_REAL": [50.0, 50.1, 50.2, 50.3, 50.4],
        "ESS_MAX": [30.72, np.nan, np.nan, np.nan, np.nan],
        "DOD(%)": [50.0, 49.9, 49.8, 49.7, 49.6],
    }).to_csv(bat_dir / "20190213.csv", index=False)
    ts_d2 = pd.date_range("2019-02-15 00:00:00", periods=5, freq="1min")
    pd.DataFrame({
        "TIME": ts_d2.strftime("%Y-%m-%d %H:%M:%S"),
        "P_PV": [2.0] * 5, "LOAD": [1.5] * 5, "P_BAT": [0.5] * 5, "P_GRID": [0.0] * 5,
        "SOC_REAL": [60.0, 60.1, 60.2, 60.3, 60.4],
        "ESS_MAX": [np.nan] * 5,  # missing entire file -> must NOT fill from 20190213.csv
        "DOD(%)": [40.0, 39.9, 39.8, 39.7, 39.6],
    }).to_csv(bat_dir / "20190215.csv", index=False)

    # Inject a nighttime >50 MW solar reading at 02:00 alongside negative midnight SCADA reading
    xlsx_path = tmp_path / "data" / "raw" / "demand" / "Electricity Demand, Solar and Wind Generation Data" / "nldc_2024.xlsx"
    df_nldc = pd.read_excel(xlsx_path, sheet_name="Sheet1")
    hrs = pd.to_datetime(df_nldc["Time"])
    df_nldc.loc[hrs.dt.hour == 2, ["Solar", "ALL_IND_SOLAR|P"]] = 1500.0
    df_nldc.to_excel(xlsx_path, sheet_name="Sheet1", index=False)

    run_milestone1(project_root=tmp_path, sync_postgres=False)
    run_milestone2(project_root=tmp_path, sync_postgres=False)
    run_milestone5(project_root=tmp_path, sync_postgres=False)
    run_milestone6_7(project_root=tmp_path, sync_postgres=False, dataset_version="v3.1")
    run_milestone9(project_root=tmp_path, sync_postgres=False, dataset_version="v3.1")
    run_milestone10(project_root=tmp_path, sync_postgres=False, dataset_version="v3.1")

    bat_v31 = pq.read_table(cfg_v31.silver_dir / "india" / "battery" / "battery_observations.parquet").to_pandas()
    # First file (5 rows) forward-filled -> 5 non-null ess_stored_energy_kwh and 4 non-null true_delta_ess_kwh; second file stays NaN
    assert bat_v31.loc[:4, "ess_max_kwh"].notna().all()
    assert bat_v31.loc[1:4, "true_delta_ess_kwh"].notna().all()
    assert bat_v31.loc[5:, "ess_max_kwh"].isna().all()
    assert bat_v31.loc[5:, "ess_stored_energy_kwh"].isna().all()

    # Solar raw value 1500.0 at 02:00 preserved (not zeroed) AND flagged
    ren_v31 = pq.read_table(cfg_v31.gold_dir / "renewable" / "india_renewable_observations_hourly.parquet").to_pandas()
    assert {"nighttime_solar_flag", "nighttime_solar_anomaly_flag", "solar_quality_flag"}.issubset(ren_v31.columns)
    assert bool(ren_v31["nighttime_solar_anomaly_flag"].any()) is True
    assert "nighttime_positive_anomaly_gt50mw" in set(ren_v31["solar_quality_flag"].unique())
    assert (ren_v31.loc[ren_v31["nighttime_solar_anomaly_flag"], "solar_mw"] >= 1500.0).all()

    # Anomaly features have separated targets and exclude them from predictors
    bat_f31 = pq.read_table(cfg_v31.features_dir / "battery_features.parquet").to_pandas()
    assert {"is_statistical_anomaly", "is_confirmed_fault", "is_anomalous"}.issubset(bat_f31.columns)
    assert (bat_f31["is_confirmed_fault"] == 0).all()
    fdef = json.loads((cfg_v31.model_ready_dir / "anomaly_detection" / "feature_definitions.json").read_text(encoding="utf-8"))
    assert "is_statistical_anomaly" not in fdef["feature_columns"]
    assert "is_confirmed_fault" not in fdef["feature_columns"]
    assert fdef["has_confirmed_fault_labels"] is False
