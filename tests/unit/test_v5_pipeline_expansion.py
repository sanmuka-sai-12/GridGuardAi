"""Unit tests for GridGuardAI v5 discovery, ingestion, cleaning, and domain Silver extensions."""

from __future__ import annotations

from pathlib import Path
import shutil

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from data_platform.cleaning.engine import _clean_single_table
from data_platform.config import dataset_version_major, ensure_platform_directories, load_pipeline_config
from data_platform.discovery.scanner import discover_sources
from data_platform.ingestion.csv_connector import CSVConnector
from data_platform.ingestion.runner import run_milestone2
from data_platform.run_discovery import run_milestone1
from data_platform.transformations.silver_v5_extensions import (
    _build_substation_load_silver,
    _build_weather_external_silver,
    _build_wind_equipment_external_silver,
)


def test_config_v5_yaml_configs_load_cleanly() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    cfg = load_pipeline_config(
        project_root=repo_root,
        config_path=repo_root / "config_v5_1" / "pipeline.yaml",
        dataset_version="v5",
    )
    assert dataset_version_major("v5") == 5
    assert cfg.cleaning_rules_dir == repo_root / "config_v5_1" / "cleaning_rules"
    assert cfg.quality_rules_dir == repo_root / "config_v5_1" / "quality_rules"
    assert ".tab" in cfg.supported_extensions
    assert "**/__MACOSX/**" in cfg.exclude_patterns

    for yml_path in sorted((repo_root / "config_v5_1").rglob("*.yaml")):
        loaded = yaml.safe_load(yml_path.read_text(encoding="utf-8"))
        assert isinstance(loaded, dict), f"Invalid YAML mapping in {yml_path}"


def test_discovery_exclude_patterns_skip_macosx_and_duplicates(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config_v5_1", tmp_path / "config_v5_1")
    for p in (
        "raw/india/grid/smart_meter/ceew_mathura_bareilly/dataverse_files",
        "raw/india/battery_reference_external/battery_alt_dataset/__MACOSX",
        "raw/india/weather/ERA5_HOURLY",
        "reference",
    ):
        (tmp_path / "data" / p).mkdir(parents=True, exist_ok=True)

    (tmp_path / "data" / "raw" / "india" / "grid" / "smart_meter" / "ceew_mathura_bareilly" / "dataverse_files" / "meter.tab").write_text(
        "meter\tDate\tt_kWh\nBR02\t2020-01-01\t1.5\n",
        encoding="utf-8",
    )
    (tmp_path / "data" / "raw" / "india" / "battery_reference_external" / "battery_alt_dataset" / "__MACOSX" / "._battery00.csv").write_bytes(b"\x00\x05\x16\x07")
    (tmp_path / "data" / "raw" / "india" / "weather" / "ERA5_HOURLY" / "HYD.csv").write_text("Date,Total\n2020-01-01,10\n", encoding="utf-8")

    cfg = load_pipeline_config(project_root=tmp_path, config_path=tmp_path / "config_v5_1" / "pipeline.yaml", dataset_version="v5")
    ensure_platform_directories(cfg)
    records, report = discover_sources(cfg)

    assert len(records) == 1
    assert report["total_files_discovered"] == 1
    assert report["skipped_excluded_files"] == 2
    assert records[0].dataset_family == "smart_meter"
    assert records[0].extension == ".tab"


def test_csv_connector_handles_tab_and_open_meteo_preamble(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config_v5_1", tmp_path / "config_v5_1")
    raw_dir = tmp_path / "data" / "raw" / "india"
    (raw_dir / "grid" / "smart_meter" / "ceew_mathura_bareilly" / "dataverse_files").mkdir(parents=True, exist_ok=True)
    (raw_dir / "weather" / "ERA5_HOURLY").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "reference").mkdir(parents=True, exist_ok=True)

    (raw_dir / "grid" / "smart_meter" / "ceew_mathura_bareilly" / "dataverse_files" / "sample.tab").write_text(
        "meter\tDate\tt_kWh\nMH01\t2020-01-01\t5.25\n",
        encoding="utf-8",
    )
    (raw_dir / "weather" / "ERA5_HOURLY" / "DELHI.csv").write_text(
        "latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation\n"
        "28.5,77.25,214.0,0,GMT,GMT\n"
        "\n"
        "time,temperature_2m (°C)\n"
        "2022-01-01T00:00,12.5\n",
        encoding="utf-8",
    )

    cfg_path = tmp_path / "config_v5_1" / "pipeline.yaml"
    cfg = load_pipeline_config(project_root=tmp_path, config_path=cfg_path, dataset_version="v5")
    ensure_platform_directories(cfg)
    records, _ = discover_sources(cfg)
    conn = CSVConnector(cfg)

    by_name = {r.file_name: r for r in records}
    r_tab = conn.ingest(by_name["sample.tab"])
    assert len(r_tab) == 1
    assert r_tab[0].row_count == 1
    t_tab = pq.read_table(tmp_path / r_tab[0].bronze_output_path).to_pandas()
    assert list(t_tab.columns) == ["meter", "Date", "t_kWh"]
    assert float(t_tab.loc[0, "t_kWh"]) == 5.25

    r_era = conn.ingest(by_name["DELHI.csv"])
    assert len(r_era) == 1
    assert r_era[0].row_count == 1
    t_era = pq.read_table(tmp_path / r_era[0].bronze_output_path).to_pandas()
    assert list(t_era.columns) == ["time", "temperature_2m (°C)"]
    assert float(t_era.loc[0, "temperature_2m (°C)"]) == 12.5

    # Ensure Milestone 1 + 2 runner routes both through registry cleanly
    run_milestone1(project_root=tmp_path, config_path=cfg_path, sync_postgres=False, dataset_version="v5")
    m2 = run_milestone2(project_root=tmp_path, config_path=cfg_path, sync_postgres=False, dataset_version="v5")
    assert m2["files_processed"] == 2
    assert m2["files_failed"] == 0


def test_clean_single_table_preserves_zero_row_parquet_and_null_columns(tmp_path: Path) -> None:
    empty_bronze = tmp_path / "bronze" / "qc_issues.parquet"
    empty_bronze.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table({"battery_id": pa.array([], type=pa.string()), "details": pa.array([], type=pa.null())}),
        empty_bronze,
    )
    cleaned = tmp_path / "cleaned" / "qc_issues.parquet"
    quarantine = tmp_path / "quarantine" / "qc_issues.parquet"
    res = _clean_single_table(
        bronze_abs=empty_bronze,
        cleaned_abs=cleaned,
        quarantine_abs=quarantine,
        family="battery_external",
        table_key="qc_issues.csv",
        rules_by_family={"battery_external": {"essential_columns_by_table": {"qc_issues": []}}},
    )
    assert res["rows_in"] == 0
    assert cleaned.exists()
    out_tbl = pq.read_table(cleaned)
    assert out_tbl.num_rows == 0
    assert pa.types.is_string(out_tbl.schema.field("details").type)


def test_v5_silver_extensions_substation_weather_and_nrel(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    shutil.copytree(repo_root / "config_v5_1", tmp_path / "config_v5_1")
    cfg = load_pipeline_config(project_root=tmp_path, config_path=tmp_path / "config_v5_1" / "pipeline.yaml", dataset_version="v5")
    ensure_platform_directories(cfg)

    # 1. Godishala sparse date forward-fill
    sub_cleaned = cfg.cleaned_dir / "substation_load" / "godishala.parquet"
    sub_cleaned.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame(
                [
                    {"DATE": "2021-01-01", "TIME": "01-00", "VOLTAGE": 11.6, "CURRENT": 102, "PF": 0.96, "POWER (KW)": 1967.0, "Temp (F)": 68.0, "Humidity (%)": 70},
                    {"DATE": None, "TIME": "02-00", "VOLTAGE": 11.5, "CURRENT": 100, "PF": 0.95, "POWER (KW)": 1900.0, "Temp (F)": 66.2, "Humidity (%)": 72},
                ]
            ),
            preserve_index=False,
        ),
        sub_cleaned,
    )
    lineage: list[dict] = []
    _build_substation_load_silver(
        cfg,
        [{"relative_path": "data/raw/india/grid/substation_load/godishala.xlsx", "bronze_output_path": "data/versions/v5/bronze/substation_load/godishala.parquet", "file_name": "godishala.xlsx", "sheet_name": "Copy of Sheet1"}],
        lineage,
    )
    god_df = pq.read_table(cfg.silver_dir / "india" / "substation_load" / "godishala_33_11kv_hourly.parquet").to_pandas()
    assert god_df["date"].notna().all()
    assert pd.Timestamp(god_df.loc[1, "date"]) == pd.Timestamp("2021-01-01")
    assert abs(float(god_df.loc[0, "temp_c"]) - 20.0) < 1e-6

    # 2. Weather external with raw preamble metadata
    raw_weather = tmp_path / "data" / "raw" / "india" / "weather" / "ERA5_HOURLY" / "DELHI.csv"
    raw_weather.parent.mkdir(parents=True, exist_ok=True)
    raw_weather.write_text(
        "latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation\n"
        "28.5,77.25,214.0,0,GMT,GMT\n\n"
        "time,temperature_2m (°C)\n2022-01-01T00:00,12.5\n",
        encoding="utf-8",
    )
    w_cleaned = cfg.cleaned_dir / "weather_external" / "delhi.parquet"
    w_cleaned.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame([{"time": "2022-01-01T00:00", "temperature_2m (°C)": 12.5, "wind_speed_10m (km/h)": 36.0}]),
            preserve_index=False,
        ),
        w_cleaned,
    )
    _build_weather_external_silver(
        cfg,
        [{"relative_path": "data/raw/india/weather/ERA5_HOURLY/DELHI.csv", "bronze_output_path": "data/versions/v5/bronze/weather_external/delhi.parquet", "file_name": "DELHI.csv"}],
        lineage,
    )
    era_df = pq.read_table(cfg.silver_dir / "india" / "weather_external" / "open_meteo_era5_hourly.parquet").to_pandas()
    assert era_df.loc[0, "city"] == "Delhi"
    assert float(era_df.loc[0, "latitude"]) == 28.5
    assert abs(float(era_df.loc[0, "wind_speed_10m_ms"]) - 10.0) < 1e-6

    # 3. Wind equipment NREL unified curve
    nrel_cleaned = cfg.cleaned_dir / "wind_equipment_external" / "t1.parquet"
    nrel_cleaned.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pandas(pd.DataFrame([{"Wind Speed [m/s]": 8.0, "Power [kW]": 1500.0, "Cp [-]": 0.45}]), preserve_index=False),
        nrel_cleaned,
    )
    _build_wind_equipment_external_silver(
        cfg,
        [{"relative_path": "data/raw/india/generation/equipment_specs/wind/nrel_turbine_models/Onshore/T1.csv", "bronze_output_path": "data/versions/v5/bronze/wind_equipment_external/t1.parquet", "file_name": "T1.csv"}],
        lineage,
    )
    nrel_df = pq.read_table(cfg.silver_dir / "equipment_external" / "nrel_turbine_power_curves.parquet").to_pandas()
    assert nrel_df.loc[0, "turbine_class"] == "Onshore"
    assert float(nrel_df.loc[0, "power_kw"]) == 1500.0
    assert bool(nrel_df.loc[0, "is_normalized"]) is False
