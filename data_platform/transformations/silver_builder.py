"""Milestone 6 & 7: Standardization & Silver Parquet generation with full lineage."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.config import (
    PipelineConfig,
    bronze_relative_subpath,
    dataset_version_major,
    ensure_platform_directories,
    load_pipeline_config,
)
from data_platform.db.postgres_sync import register_pipeline_run_pg, resolve_pg_sync_mode
from data_platform.logging_utils import get_logger
from data_platform.profiling.schema_discovery import SIMBENCH_STRING_ID_COLS
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry
from data_platform.standardization.normalizer import (
    StandardizationContext,
    load_standardization_context,
    normalize_snake_case,
    parse_excel_serial_or_datetime,
    standardize_dataframe,
    standardize_state_name,
)
from data_platform.standardization.timezone_geo import normalize_timestamp_to_utc

META_FLAGS = ("missing_fields_count", "quality_flag", "is_business_key_duplicate", "outlier_flag")

SIMBENCH_NUMERIC_COLS = {
    "x", "y", "pDCLine", "relPLosses", "fixPLosses", "pMax", "qMinA", "qMinB", "qMaxA", "qMaxB",
    "dspf", "pExtNet", "qExtNet", "pWardShunt", "qWardShunt", "rXWard", "xXWard", "vmXWard",
    "length", "loadingMax", "r", "b", "iMax", "pLoad", "qLoad", "sR", "vmSetp", "vaSetp",
    "vmR", "vmMin", "vmMax", "pPP", "qPP", "pMin", "qMin", "qMax", "pRES", "qRES",
    "pStor", "qStor", "chargeLevel", "eStore", "etaStore", "sdStore", "tappos",
    "vmHV", "vmLV", "va0", "vmImp", "pCu", "pFe", "iNoLoad", "dVm", "dVa", "tapNeutr", "tapMin", "tapMax",
    "pload", "qload", "Wind_p", "PV_p", "RES_p", "Slack_vm",
}


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _cleaned_path_for(config: PipelineConfig, rec: dict[str, object]) -> Path:
    return config.cleaned_dir.joinpath(*bronze_relative_subpath(config, str(rec["bronze_output_path"])))


def _cast_numeric_cols(df: pd.DataFrame, cols: list[str] | set[str]) -> pd.DataFrame:
    for col in cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    return df


def _write_silver_parquet(df: pd.DataFrame, out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(table, out_path, compression="snappy")
    return len(df)


def _build_demand_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    out_dir = config.silver_dir / "india" / "demand"
    gen_dir = config.silver_dir / "india" / "generation"
    nldc_frames: list[pd.DataFrame] = []
    nldc_sources: list[str] = []

    for rec in records:
        p = _cleaned_path_for(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        sheet = str(rec["sheet_name"] or "")
        df = pq.read_table(p).to_pandas()

        if rel.lower().endswith(".csv"):
            df_std, col_map = standardize_dataframe(df, "demand_daily", ctx)
            num_cols = [c for c in df_std.columns if c not in {"date", *META_FLAGS}]
            df_std = _cast_numeric_cols(df_std, num_cols)
            if "daily_energy_met" in rel.lower():
                if "total" in df_std.columns:
                    df_std["total_mwh"] = df_std["total"] * ctx.conversions["mu_to_mwh"]["factor"]
                    col_map["total_mwh"] = "Total * 1000 (MU -> MWh)"
                target = out_dir / "daily_demand.parquet"
            else:
                target = out_dir / "daily_peak.parquet"
            if config.dataset_version != "v1":
                df_std["dataset_version"] = config.dataset_version
            rows = _write_silver_parquet(df_std, target)
            lineage.append(
                {
                    "silver_path": target.relative_to(config.project_root).as_posix(),
                    "source_files": [rel],
                    "row_count": rows,
                    "column_count": len(df_std.columns),
                    "column_lineage": col_map,
                }
            )
        elif sheet in {"Sheet1", "Report"}:
            mkey = "nldc_report" if sheet == "Report" else "nldc_sheet1"
            df_std, _ = standardize_dataframe(df, mkey, ctx)
            num_cols = [c for c in df_std.columns if c not in {"timestamp", *META_FLAGS}]
            df_std = _cast_numeric_cols(df_std, num_cols)
            df_std["source_file"] = str(rec["file_name"])
            df_std["source_sheet"] = sheet
            if dataset_version_major(config.dataset_version) >= 4:
                df_std["source_dataset"] = "nldc_report_hourly" if sheet == "Report" else "nldc_scada_10s"
            nldc_frames.append(df_std)
            nldc_sources.append(f"{rel}::{sheet}")

    if nldc_frames:
        combined = pd.concat(nldc_frames, ignore_index=True, sort=False)
        if "timestamp" in combined.columns:
            combined = combined.sort_values("timestamp").reset_index(drop=True)
        if config.dataset_version != "v1" and "timestamp" in combined.columns:
            ts_hr = pd.to_datetime(combined["timestamp"], errors="coerce").dt.hour
            s_pref = (
                combined["solar_mw"].where(combined["solar_mw"].notna(), combined["solar_nldc_mw"])
                if "solar_nldc_mw" in combined.columns
                else combined.get("solar_mw", pd.Series(np.nan, index=combined.index))
            )
            s_num = pd.to_numeric(s_pref, errors="coerce")
            combined["nighttime_solar_flag"] = ((ts_hr >= 0) & (ts_hr < 5) & (s_num > 0.0)).astype(bool)
            combined["nighttime_solar_anomaly_gt50mw"] = ((ts_hr >= 0) & (ts_hr < 5) & (s_num > 50.0)).astype(bool)
            if dataset_version_major(config.dataset_version) >= 4:
                if "total_generation_mw" in combined.columns:
                    tg = pd.to_numeric(combined["total_generation_mw"], errors="coerce")
                    run_ids = tg.ne(tg.shift()).cumsum()
                    run_lens = tg.groupby(run_ids, sort=False).transform("size")
                    combined["generation_freeze_flag"] = (tg.notna() & (run_lens >= 3)).astype(bool)
                else:
                    combined["generation_freeze_flag"] = False
            combined["dataset_version"] = config.dataset_version
        target = gen_dir / "nldc_generation_hourly.parquet"
        rows = _write_silver_parquet(combined, target)
        lineage.append(
            {
                "silver_path": target.relative_to(config.project_root).as_posix(),
                "source_files": nldc_sources,
                "row_count": rows,
                "column_count": len(combined.columns),
                "notes": "Unified NLDC hourly/interval demand, solar, wind, and generation workbooks",
            }
        )


def _build_weather_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    out_dir = config.silver_dir / "india" / "weather"
    nasa_dfs: list[pd.DataFrame] = []
    nasa_sources: list[str] = []

    for rec in records:
        p = _cleaned_path_for(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        fn = str(rec["file_name"]).lower()
        df = pq.read_table(p).to_pandas()

        if fn == "telangana.csv":
            df_std, col_map = standardize_dataframe(df, "weather_telangana", ctx)
            num_cols = [c for c in df_std.columns if c not in {"date", *META_FLAGS}]
            df_std = _cast_numeric_cols(df_std, num_cols)
            k_offset = ctx.conversions["kelvin_to_celsius"]["offset"]
            for kcol in [c for c in df_std.columns if "temperature" in c or c.startswith("utci_")]:
                c_name = f"{kcol}_c"
                df_std[c_name] = df_std[kcol] + k_offset
                col_map[c_name] = f"{col_map.get(kcol, kcol)} + ({k_offset}) [K -> degC]"
            if {"10m_u_component_of_wind_mean", "10m_v_component_of_wind_mean"}.issubset(df_std.columns):
                df_std["wind_speed_10m_mean_ms"] = np.sqrt(
                    df_std["10m_u_component_of_wind_mean"] ** 2 + df_std["10m_v_component_of_wind_mean"] ** 2
                )
                col_map["wind_speed_10m_mean_ms"] = "sqrt(u_mean^2 + v_mean^2)"
            if "surface_solar_radiation_downwards_mean" in df_std.columns:
                df_std["ssrd_mean_wh_m2"] = (
                    df_std["surface_solar_radiation_downwards_mean"] * ctx.conversions["j_m2_day_to_wh_m2"]["factor"]
                )
                col_map["ssrd_mean_wh_m2"] = "surface_solar_radiation_downwards_mean / 3600 [J/m2 -> Wh/m2]"

            if config.dataset_version != "v1":
                df_std["dataset_version"] = config.dataset_version
                df_std["source_tz"] = "date_only"
                df_std["interval_convention"] = "calendar_day"
                df_std["wind_speed_method"] = "vector_mean_sqrt_u2_v2"

            target = out_dir / "telangana_weather_daily.parquet"
            if config.dataset_version != "v1":
                df_std["dataset_version"] = config.dataset_version
            rows = _write_silver_parquet(df_std, target)
            lineage.append(
                {
                    "silver_path": target.relative_to(config.project_root).as_posix(),
                    "source_files": [rel],
                    "row_count": rows,
                    "column_count": len(df_std.columns),
                    "column_lineage": col_map,
                }
            )
        else:
            df_std, _ = standardize_dataframe(df, "weather_nasa", ctx)
            rename_param = {
                "t2m": "temperature_2m_c",
                "qv2m": "specific_humidity_g_kg",
                "allsky_sfc_sw_dwn": "solar_irradiance_wh_m2",
                "ws10m": "wind_speed_10m_ms",
            }
            df_std = df_std.rename(columns={k: v for k, v in rename_param.items() if k in df_std.columns})
            val_cols = [v for v in rename_param.values() if v in df_std.columns]
            df_std = _cast_numeric_cols(df_std, val_cols)
            keep_cols = ["timestamp", *val_cols]
            nasa_dfs.append(df_std[keep_cols])
            nasa_sources.append(rel)

    if nasa_dfs:
        merged = nasa_dfs[0]
        for nxt in nasa_dfs[1:]:
            merged = pd.merge(merged, nxt, on="timestamp", how="outer")
        merged = merged.sort_values("timestamp").reset_index(drop=True)
        if config.dataset_version != "v1":
            merged["dataset_version"] = config.dataset_version
            merged["source_tz"] = "NASA_LST_78E"
            merged["interval_convention"] = "interval_start_1h"
            merged["ts_utc"] = normalize_timestamp_to_utc(merged["timestamp"], source_tz="NASA_LST_78E")
            merged["ts_ist"] = merged["ts_utc"].dt.tz_convert("Asia/Kolkata")
        target = out_dir / "nasa_weather_hourly.parquet"
        rows = _write_silver_parquet(merged, target)
        lineage.append(
            {
                "silver_path": target.relative_to(config.project_root).as_posix(),
                "source_files": nasa_sources,
                "row_count": rows,
                "column_count": len(merged.columns),
                "notes": "Merged NASA/POWER hourly Temperature, Humidity, Solar_radiation, Wind on timestamp",
            }
        )


def _build_battery_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    target = config.silver_dir / "india" / "battery" / "battery_observations.parquet"
    target.parent.mkdir(parents=True, exist_ok=True)
    writer: pq.ParquetWriter | None = None
    total_rows = 0
    sources: list[str] = []
    col_map_sample: dict[str, str] = {}

    num_cols = {
        "pv_power_kw", "load_power_kw", "battery_power_kw", "grid_power_kw",
        "battery_energy_kwh", "delta_ess_kwh", "state_of_charge_pct", "ess_max_kwh",
        "ess_initial_kwh", "bdr_kwh", "bdr_min_kwh", "bdr_max_kwh", "depth_of_discharge_pct",
    }

    try:
        prev_last_ts: pd.Timestamp | None = None
        prev_last_stored_energy_kwh: float | None = None
        running_seg_id = 0
        cap_files_checked = 0
        cap_files_ffilled = 0
        cap_files_missing_all: list[str] = []
        cap_files_missing_row0: list[str] = []
        cap_files_multi_values: list[str] = []
        total_non_null_ess_max = 0
        total_non_null_stored = 0
        total_non_null_true_delta = 0
        for rec in records:
            p = _cleaned_path_for(config, rec)
            if not p.exists():
                continue
            df = pq.read_table(p).to_pandas()
            df_std, col_map = standardize_dataframe(df, "battery", ctx)
            if not col_map_sample:
                col_map_sample = col_map
            df_std = _cast_numeric_cols(df_std, num_cols)
            df_std["source_file"] = str(rec["file_name"])
            for c in ("quality_flag", "outlier_flag", "source_file"):
                if c in df_std.columns:
                    df_std[c] = df_std[c].astype(str)
            if "missing_fields_count" in df_std.columns:
                df_std["missing_fields_count"] = pd.to_numeric(df_std["missing_fields_count"], errors="coerce").fillna(0).astype("int64")
            if "is_business_key_duplicate" in df_std.columns:
                df_std["is_business_key_duplicate"] = df_std["is_business_key_duplicate"].astype(bool)
            if config.dataset_version != "v1":
                df_std["dataset_version"] = config.dataset_version
                df_std["source_tz"] = "unidentified_local"
                df_std["interval_convention"] = "instantaneous_1min"
                if "ess_max_kwh" in df_std.columns:
                    cap_files_checked += 1
                    raw_cap = df_std["ess_max_kwh"]
                    non_null_cap = raw_cap.dropna()
                    if non_null_cap.empty:
                        cap_files_missing_all.append(str(rec["file_name"]))
                    else:
                        if pd.isna(raw_cap.iloc[0]):
                            cap_files_missing_row0.append(str(rec["file_name"]))
                        if non_null_cap.nunique() > 1:
                            cap_files_multi_values.append(str(rec["file_name"]))
                        # Forward-fill strictly within this daily file (and site group if present); never fill across files
                        site_col = next((c for c in ("site_id", "site") if c in df_std.columns), None)
                        if site_col:
                            df_std["ess_max_kwh"] = df_std.groupby(site_col, sort=False)["ess_max_kwh"].ffill()
                        else:
                            df_std["ess_max_kwh"] = df_std["ess_max_kwh"].ffill()
                        cap_files_ffilled += 1
                    total_non_null_ess_max += int(df_std["ess_max_kwh"].notna().sum())
                if {"state_of_charge_pct", "ess_max_kwh"}.issubset(df_std.columns):
                    df_std["ess_stored_energy_kwh"] = (df_std["state_of_charge_pct"] / 100.0) * df_std["ess_max_kwh"]
                    total_non_null_stored += int(df_std["ess_stored_energy_kwh"].notna().sum())
                if dataset_version_major(config.dataset_version) >= 4 and "state_of_charge_pct" in df_std.columns:
                    # depth_of_discharge_pct stays daily Row-0 summary (BDR / ESS_MAX * 100); instantaneous DOD derives from SOC
                    df_std["instantaneous_dod_pct"] = (100.0 - df_std["state_of_charge_pct"]).clip(lower=0.0, upper=100.0)
                ts_bat = pd.to_datetime(df_std["timestamp"], errors="coerce")
                dt_bat = ts_bat.diff().dt.total_seconds()
                if len(ts_bat) > 0 and prev_last_ts is not None and pd.notna(ts_bat.iloc[0]):
                    dt_bat.iloc[0] = (ts_bat.iloc[0] - prev_last_ts).total_seconds()
                is_dup = ts_bat.duplicated(keep="first")
                if len(ts_bat) > 0 and prev_last_ts is not None and pd.notna(ts_bat.iloc[0]) and ts_bat.iloc[0] == prev_last_ts:
                    is_dup.iloc[0] = True
                is_break = dt_bat.isna() | (dt_bat != 60.0) | is_dup
                seg_offsets = is_break.cumsum().astype("int64")
                if running_seg_id > 0 and len(seg_offsets) > 0 and not bool(is_break.iloc[0]):
                    # Continuous 60s transition from previous file retains running_seg_id
                    df_std["segment_id"] = running_seg_id + seg_offsets
                else:
                    df_std["segment_id"] = running_seg_id + seg_offsets
                running_seg_id = int(df_std["segment_id"].max()) if len(df_std) > 0 else running_seg_id
                df_std["gap_flag"] = ((dt_bat.notna() & (dt_bat != 60.0)) | is_dup).astype("int8")
                if "ess_stored_energy_kwh" in df_std.columns:
                    prev_energy = df_std["ess_stored_energy_kwh"].shift(1)
                    if len(prev_energy) > 0 and prev_last_stored_energy_kwh is not None:
                        prev_energy.iloc[0] = prev_last_stored_energy_kwh
                    df_std["true_delta_ess_kwh"] = (
                        df_std["ess_stored_energy_kwh"] - prev_energy
                    ).where((dt_bat == 60.0) & (~is_dup))
                    total_non_null_true_delta += int(df_std["true_delta_ess_kwh"].notna().sum())
                    if len(df_std) > 0 and pd.notna(df_std["ess_stored_energy_kwh"].iloc[-1]):
                        prev_last_stored_energy_kwh = float(df_std["ess_stored_energy_kwh"].iloc[-1])
                    else:
                        prev_last_stored_energy_kwh = None
                if len(ts_bat) > 0 and pd.notna(ts_bat.iloc[-1]):
                    prev_last_ts = ts_bat.iloc[-1]

            table = pa.Table.from_pandas(df_std, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(target, table.schema, compression="snappy")
            else:
                table = table.cast(writer.schema)
            writer.write_table(table)
            total_rows += len(df_std)
            sources.append(str(rec["relative_path"]))
    finally:
        if writer is not None:
            writer.close()

    if total_rows > 0 or target.exists():
        lineage.append(
            {
                "silver_path": target.relative_to(config.project_root).as_posix(),
                "source_files": sources,
                "row_count": total_rows,
                "column_count": len(col_map_sample) + 1,
                "column_lineage": col_map_sample,
                "capacity_propagation_audit": {
                    "files_checked": cap_files_checked,
                    "files_forward_filled": cap_files_ffilled,
                    "files_missing_capacity": cap_files_missing_all[:20],
                    "files_missing_row0_capacity": cap_files_missing_row0[:20],
                    "files_multiple_capacity_values": cap_files_multi_values[:20],
                    "non_null_ess_max_rows": total_non_null_ess_max,
                    "non_null_stored_energy_rows": total_non_null_stored,
                    "non_null_true_delta_rows": total_non_null_true_delta,
                },
            }
        )


def _canonical_state_str(raw: object, aliases: dict[str, str]) -> str:
    """Resolve a single raw state string through the controlled state alias dictionary."""
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        return ""
    txt = str(raw).strip()
    if not txt or txt.lower() in {"nan", "none"}:
        return ""
    return aliases.get(txt.upper(), txt.title() if txt.isupper() else txt)


def _normalize_chetna_unit(series: pd.Series) -> pd.Series:
    """Normalize CHETNA numeric unit IDs such as '0.0' -> '0' consistently across tables."""
    s = series.where(series.notna(), "").astype(str).str.strip()
    return s.str.replace(r"^(\d+)\.0+$", r"\1", regex=True)


def _build_chetna_plant_state_map(
    daily_parquet: Path,
    inv_state_map: dict[str, str],
    ctx: StandardizationContext,
) -> dict[str, str]:
    """Build canonical plant_name -> state_name map using non-corrupted modal daily states and inventory fallback."""
    pf = pq.ParquetFile(daily_parquet)
    cols = set(pf.schema.names)
    state_col = "state" if "state" in cols else ("state_name" if "state_name" in cols else "")
    if not state_col or "plant_name" not in cols or "date" not in cols:
        return dict(inv_state_map)

    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    bad_dates = {"2019-10-29", "2019-10-30", "2019-10-31"}
    for batch in pf.iter_batches(batch_size=200_000, columns=["plant_name", state_col, "date"]):
        bdf = batch.to_pandas()
        d_str = bdf["date"].astype(str).str.strip().str.slice(0, 10)
        bdf = bdf[~d_str.isin(bad_dates)]
        if bdf.empty:
            continue
        grp = bdf.groupby(["plant_name", state_col], dropna=True).size()
        for (plant, st), cnt in grp.items():
            p_key = str(plant).strip()
            s_val = _canonical_state_str(st, ctx.state_aliases)
            if p_key and s_val:
                counts[p_key][s_val] += int(cnt)

    resolved: dict[str, str] = {}
    for p_key, st_counts in counts.items():
        resolved[p_key] = max(st_counts.items(), key=lambda kv: kv[1])[0]
    for p_key, s_val in inv_state_map.items():
        if p_key not in resolved and s_val:
            resolved[p_key] = s_val
    return resolved


_CEA_KNOWN_REGIONS = {"NORTHERN", "WESTERN", "SOUTHERN", "EASTERN", "NORTH EASTERN", "BHUTAN IMP."}


def _parse_cea_hierarchy(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Parse CEA regional-generation merged hierarchy into clean station/unit rows and subtotals."""
    records: list[dict[str, Any]] = []
    cur_region = ""
    cur_state = ""
    cur_sector = ""
    cur_type = ""
    cur_station = ""
    num_cols = ("monitored_cap_mw", "today_prog_mu", "today_actual_mu", "fy_prog_mu", "fy_actual_mu", "coal_stock_days", "cap_under_outage_mw")

    for row_idx, row in df.iterrows():
        label = str(row.get("power_station") or "").strip()
        col2 = str(row.get("col_2") or "").strip()
        col3 = str(row.get("col_3") or "").strip()
        col5 = str(row.get("col_5") or "").strip()
        col6 = str(row.get("col_6") or "").strip()
        has_num = any(pd.notna(row.get(c)) for c in num_cols if c in df.columns)

        row_kind = "metadata"
        unit_number = ""
        status_code = ""
        station_name = ""

        if not label or label.lower() == "nan":
            if "remarks" in col2.lower() or "report version" in col2.lower():
                row_kind = "footer_note"
            else:
                row_kind = "metadata"
        elif label.startswith("Note:"):
            row_kind = "footer_note"
        elif label == "REGION TOTAL":
            row_kind = "region_total"
        elif label == "STATE TOTAL":
            row_kind = "state_total"
        elif label == "SECTOR:":
            cur_sector = "" if col5.lower() == "nan" else col5
            row_kind = "sector_total"
        elif label == "TYPE:":
            cur_type = "" if col5.lower() == "nan" else col5
            row_kind = "type_total"
        elif not has_num and (label.upper() in _CEA_KNOWN_REGIONS or (cur_region == "" and label.isupper())):
            cur_region = label
            cur_state = ""
            cur_sector = ""
            cur_type = ""
            cur_station = ""
            row_kind = "region_header"
        elif not has_num and label.isupper():
            cur_state = label
            cur_sector = ""
            cur_type = ""
            cur_station = ""
            row_kind = "state_header"
        elif label == "Unit":
            row_kind = "unit"
            station_name = cur_station
            unit_number = "" if col3.lower() == "nan" else col3
            status_code = "" if col6.lower() == "nan" else col6
        else:
            cur_station = label
            row_kind = "station"
            station_name = label

        entry: dict[str, Any] = {
            "source_row_index": int(row_idx),
            "row_kind": row_kind,
            "region": cur_region,
            "state": cur_state,
            "sector": cur_sector,
            "fuel_type": cur_type,
            "station_name": station_name,
            "power_station": label if label.lower() != "nan" else "",
            "unit_number": unit_number,
            "status_code": status_code,
        }
        for c in num_cols:
            if c in df.columns:
                entry[c] = row.get(c)
        for c in ("outage_date", "expected_sync_date", "remarks", *META_FLAGS):
            if c in df.columns:
                entry[c] = row.get(c)
        records.append(entry)

    parsed = pd.DataFrame(records)
    detail_df = parsed[parsed["row_kind"].isin({"station", "unit"})].reset_index(drop=True)
    subtotal_df = parsed[parsed["row_kind"].isin({"region_total", "state_total", "sector_total", "type_total"})].reset_index(drop=True)
    return detail_df, subtotal_df


def _build_diesel_and_generation_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    diesel_records: list[dict[str, object]],
    gen_records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    out_dir = config.silver_dir / "india" / "diesel"
    is_v4 = dataset_version_major(config.dataset_version) >= 4
    inv_state_map: dict[str, str] = {}
    ordered_diesel = sorted(diesel_records, key=lambda r: 0 if "inventory" in str(r["relative_path"]).lower() else 1)

    for rec in ordered_diesel:
        p = _cleaned_path_for(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        if "daily" in rel.lower():
            target = out_dir / "diesel_daily_generation.parquet"
            target.parent.mkdir(parents=True, exist_ok=True)
            pf = pq.ParquetFile(p)
            writer: pq.ParquetWriter | None = None
            total_rows = 0
            col_map_saved: dict[str, str] = {}
            canonical_state_map = _build_chetna_plant_state_map(p, inv_state_map, ctx) if is_v4 else {}
            num_cols = {
                "actual_gwh", "net_generation_gwh", "emissions_tonnes",
                "emissions_tonnes_lower_95", "emissions_tonnes_upper_95",
                "emissions_tonnes_knn_q05", "emissions_tonnes_knn_q95",
            }
            str_cols = ("state_name", "raw_state_name", "date", "plant_name", "unit", "unit_raw", "plant_type", "fiscal_year", "outage_flag", "prediction_flag", "quality_flag", "outlier_flag", "value_origin", "vendor_flag_raw", "diesel_quality_status", "data_granularity", "dataset_version")
            try:
                for batch in pf.iter_batches(batch_size=100_000):
                    df = batch.to_pandas()
                    df_std, col_map = standardize_dataframe(df, "diesel_daily", ctx)
                    if not col_map_saved:
                        col_map_saved = col_map
                    df_std = _cast_numeric_cols(df_std, num_cols)
                    if "actual_gwh" in df_std.columns:
                        df_std["actual_mwh"] = df_std["actual_gwh"] * ctx.conversions["gwh_to_mwh"]["factor"]
                    if "plant_type" in df_std.columns:
                        if is_v4:
                            df_std["plant_type"] = df_std["plant_type"].where(df_std["plant_type"].notna(), "").astype(str).str.strip()
                        df_std["is_diesel_unit"] = df_std["plant_type"].astype(str).str.strip().str.upper() == "THER (DG)"
                    if is_v4:
                        if "unit" in df_std.columns:
                            df_std["unit_raw"] = df_std["unit"].where(df_std["unit"].notna(), "").astype(str)
                            df_std["unit"] = _normalize_chetna_unit(df_std["unit"])
                        if "state_name" in df_std.columns and "plant_name" in df_std.columns:
                            raw_state = df_std["state_name"].where(df_std["state_name"].notna(), "").astype(str).str.strip()
                            df_std["raw_state_name"] = raw_state
                            mapped_state = df_std["plant_name"].astype(str).str.strip().map(canonical_state_map)
                            df_std["state_name"] = mapped_state.where(mapped_state.notna(), raw_state)
                            df_std["state_corrected_flag"] = (df_std["state_name"] != raw_state).astype(bool)
                    if config.dataset_version != "v1":
                        df_std["dataset_version"] = config.dataset_version
                        df_std["data_granularity"] = "daily_generation"
                        pflag = df_std["prediction_flag"].fillna("").astype(str).str.strip() if "prediction_flag" in df_std.columns else pd.Series("", index=df_std.index)
                        pflag_upper = pflag.str.upper()
                        df_std["value_origin"] = np.where(pflag == "", "unknown", "flagged_source_indicator")
                        df_std["vendor_flag_raw"] = pflag
                        df_std["is_vendor_flagged"] = (pflag != "").astype(bool)
                        df_std["diesel_quality_status"] = np.where(
                            pflag_upper == "",
                            "unflagged",
                            "vendor_flagged_" + pflag_upper,
                        )
                    for c in str_cols:
                        if c in df_std.columns:
                            df_std[c] = df_std[c].where(df_std[c].notna(), "").astype(str)
                    if "missing_fields_count" in df_std.columns:
                        df_std["missing_fields_count"] = pd.to_numeric(df_std["missing_fields_count"], errors="coerce").fillna(0).astype("int64")
                    if "is_business_key_duplicate" in df_std.columns:
                        df_std["is_business_key_duplicate"] = df_std["is_business_key_duplicate"].astype(bool)
                    table = pa.Table.from_pandas(df_std, preserve_index=False)
                    if writer is None:
                        writer = pq.ParquetWriter(target, table.schema, compression="snappy")
                    else:
                        table = table.cast(writer.schema)
                    writer.write_table(table)
                    total_rows += len(df_std)
            finally:
                if writer is not None:
                    writer.close()

            lineage.append(
                {
                    "silver_path": target.relative_to(config.project_root).as_posix(),
                    "source_files": [rel],
                    "row_count": total_rows,
                    "column_count": len(col_map_saved) + 2,
                    "column_lineage": col_map_saved,
                }
            )
        else:
            df = pq.read_table(p).to_pandas()
            df_std, col_map = standardize_dataframe(df, "diesel_inventory", ctx)
            num_cols = [
                c for c in df_std.columns
                if any(tok in c for tok in ("mw", "mu", "consumption", "gcv", "co2", "emission", "pct", "gwh", "latitude", "longitude", "year"))
                and c not in {"fiscal_year"}
            ]
            df_std = _cast_numeric_cols(df_std, num_cols)
            if "type" in df_std.columns:
                if is_v4:
                    df_std["type"] = df_std["type"].where(df_std["type"].notna(), "").astype(str).str.strip()
                df_std["is_diesel_unit"] = df_std["type"].astype(str).str.upper().str.contains("DG|DIESEL", regex=True)
            if is_v4:
                if "unit" in df_std.columns:
                    df_std["unit_raw"] = df_std["unit"].where(df_std["unit"].notna(), "").astype(str)
                    df_std["unit"] = _normalize_chetna_unit(df_std["unit"])
                if {"plant_name", "state_id"}.issubset(df_std.columns):
                    for pname, sid in zip(df_std["plant_name"], df_std["state_id"]):
                        p_str = str(pname or "").strip()
                        s_norm = _canonical_state_str(sid, ctx.state_aliases)
                        if p_str and s_norm:
                            inv_state_map.setdefault(p_str, s_norm)
            target = out_dir / "diesel_plant_inventory.parquet"
            if config.dataset_version != "v1":
                df_std["dataset_version"] = config.dataset_version
            rows = _write_silver_parquet(df_std, target)
            lineage.append(
                {
                    "silver_path": target.relative_to(config.project_root).as_posix(),
                    "source_files": [rel],
                    "row_count": rows,
                    "column_count": len(df_std.columns),
                    "column_lineage": col_map,
                }
            )

    for rec in gen_records:
        p = _cleaned_path_for(config, rec)
        if not p.exists():
            continue
        df = pq.read_table(p).to_pandas()
        cea_names = [
            "power_station", "col_2", "col_3", "col_4", "col_5", "col_6", "col_7",
            "monitored_cap_mw", "today_prog_mu", "today_actual_mu", "fy_prog_mu", "fy_actual_mu",
            "coal_stock_days", "cap_under_outage_mw", "outage_date", "col_16", "expected_sync_date", "remarks",
        ]
        if len(df.columns) >= 18:
            rename = {df.columns[i]: cea_names[i] for i in range(18)}
            df = df.rename(columns=rename)
            if not is_v4:
                df = df.drop(columns=[c for c in ("col_2", "col_3", "col_4", "col_5", "col_6", "col_7", "col_16") if c in df.columns])
        df = _cast_numeric_cols(df, ["monitored_cap_mw", "today_prog_mu", "today_actual_mu", "fy_prog_mu", "fy_actual_mu", "coal_stock_days", "cap_under_outage_mw"])
        if is_v4:
            detail_df, subtotal_df = _parse_cea_hierarchy(df)
            target = config.silver_dir / "india" / "generation" / "regional_generation_reference.parquet"
            rows = _write_silver_parquet(detail_df, target)
            sub_target = config.silver_dir / "india" / "generation" / "regional_generation_subtotals.parquet"
            sub_rows = _write_silver_parquet(subtotal_df, sub_target)
            lineage.append(
                {
                    "silver_path": target.relative_to(config.project_root).as_posix(),
                    "source_files": [str(rec["relative_path"])],
                    "row_count": rows,
                    "column_count": len(detail_df.columns),
                    "subtotal_rows_separated": sub_rows,
                    "subtotal_silver_path": sub_target.relative_to(config.project_root).as_posix(),
                }
            )
            lineage.append(
                {
                    "silver_path": sub_target.relative_to(config.project_root).as_posix(),
                    "source_files": [str(rec["relative_path"])],
                    "row_count": sub_rows,
                    "column_count": len(subtotal_df.columns),
                    "derived_from": "cea_hierarchy_subtotals",
                }
            )
            continue
        target = config.silver_dir / "india" / "generation" / "regional_generation_reference.parquet"
        rows = _write_silver_parquet(df, target)
        lineage.append(
            {
                "silver_path": target.relative_to(config.project_root).as_posix(),
                "source_files": [str(rec["relative_path"])],
                "row_count": rows,
                "column_count": len(df.columns),
            }
        )


def _extract_cat_3512b_50hz_curve(pdf_all: pd.DataFrame) -> pd.DataFrame:
    """Extract 50 Hz Caterpillar 3512B Standby & Prime Low-Fuel curves from LEHE1245-05.pdf text."""
    sub = pdf_all[pdf_all["source_file"].astype(str).str.contains("LEHE1245", case=False, na=False)]
    if sub.empty:
        return pd.DataFrame()
    page3 = sub[sub["page_number"].astype(str) == "3"]
    txt = str(page3.iloc[0]["text"]) if not page3.empty else "\n".join(sub["text"].astype(str))
    rows: list[dict[str, object]] = []
    for load_pct in (100, 75, 50, 25):
        pattern = rf"{load_pct}% load with fan[^\n]*\n\s*([0-9]+(?:\.[0-9]+)?)\n\s*\([^)]+\)\n\s*([0-9]+(?:\.[0-9]+)?)"
        m = re.search(pattern, txt)
        if m:
            standby_lhr, prime_lhr = float(m.group(1)), float(m.group(2))
            rows.append({
                "model_name": "Cat 3512B",
                "duty_rating": "Standby",
                "frequency_hz": 50,
                "rated_power_kw": 1400.0,
                "rated_apparent_power_kva": 1750.0,
                "load_percent": float(load_pct),
                "fuel_l_per_hour": standby_lhr,
                "source_datasheet": "LEHE1245-05.pdf",
            })
            rows.append({
                "model_name": "Cat 3512B",
                "duty_rating": "Prime",
                "frequency_hz": 50,
                "rated_power_kw": 1280.0,
                "rated_apparent_power_kva": 1600.0,
                "load_percent": float(load_pct),
                "fuel_l_per_hour": prime_lhr,
                "source_datasheet": "LEHE1245-05.pdf",
            })
    return pd.DataFrame(rows)


def _build_equipment_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    out_dir = config.silver_dir / "equipment"
    is_v4 = dataset_version_major(config.dataset_version) >= 4
    pdf_frames: list[pd.DataFrame] = []
    pdf_sources: list[str] = []

    for rec in records:
        p = _cleaned_path_for(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        low = rel.lower()
        df = pq.read_table(p).to_pandas()

        if low.endswith(".pdf"):
            df["source_file"] = str(rec["file_name"])
            pdf_frames.append(df)
            pdf_sources.append(rel)
            continue

        df_std, col_map = standardize_dataframe(df, "equipment", ctx)
        if "cec modules" in low:
            num_cols = [c for c in df_std.columns if c not in {"name", "manufacturer", "technology", "bipv", "version", "date", *META_FLAGS}]
            target = out_dir / "pv_modules.parquet"
        elif "cec inverters" in low:
            num_cols = [c for c in df_std.columns if c not in {"name", "cec_date", "cec_hybrid", *META_FLAGS}]
            target = out_dir / "pv_inverters.parquet"
        elif "iea_reference" in low:
            num_cols = [c for c in df_std.columns if c not in META_FLAGS]
            target = out_dir / "wind_turbine_power_curves.parquet"
        else:
            num_cols = ["rated_power_kw", "load_percent", "fuel_l_per_hour"]
            if is_v4:
                df_std["model_name"] = "Cat C7.1"
                df_std["frequency_hz"] = 60
                df_std["source_file"] = str(rec["file_name"])
            target = out_dir / "diesel_fuel_curves.parquet"

        df_std = _cast_numeric_cols(df_std, num_cols)
        rows = _write_silver_parquet(df_std, target)
        lineage.append(
            {
                "silver_path": target.relative_to(config.project_root).as_posix(),
                "source_files": [rel],
                "row_count": rows,
                "column_count": len(df_std.columns),
                "column_lineage": col_map,
            }
        )

    if pdf_frames:
        pdf_all = pd.concat(pdf_frames, ignore_index=True)
        target = out_dir / "diesel_datasheet_pages.parquet"
        rows = _write_silver_parquet(pdf_all, target)
        lineage.append(
            {
                "silver_path": target.relative_to(config.project_root).as_posix(),
                "source_files": pdf_sources,
                "row_count": rows,
                "column_count": len(pdf_all.columns),
            }
        )
        if is_v4:
            df_50hz = _extract_cat_3512b_50hz_curve(pdf_all)
            if not df_50hz.empty:
                target_50 = out_dir / "diesel_50hz_fuel_curves.parquet"
                r50 = _write_silver_parquet(df_50hz, target_50)
                lineage.append(
                    {
                        "silver_path": target_50.relative_to(config.project_root).as_posix(),
                        "source_files": [s for s in pdf_sources if "lehe1245" in s.lower()],
                        "row_count": r50,
                        "column_count": len(df_50hz.columns),
                    }
                )


def _build_simbench_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    sb_dir = config.silver_dir / "simbench"
    prof_dir = sb_dir / "profiles"

    for rec in records:
        p = _cleaned_path_for(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        stem = Path(rel).stem
        df = pq.read_table(p).to_pandas()
        df_std, col_map = standardize_dataframe(df, "simbench", ctx, preserve_exact_columns=True)

        if "Profile" in stem:
            is_v4 = dataset_version_major(config.dataset_version) >= 4
            if "time" in df_std.columns:
                df_std["timestamp"] = parse_excel_serial_or_datetime(df_std["time"])
                col_map["timestamp"] = "time (%d.%m.%Y %H:%M -> datetime64)"
                if is_v4:
                    df_std["step_index"] = np.arange(len(df_std), dtype="int64")
                    parsed_local = pd.to_datetime(df_std["time"], format="%d.%m.%Y %H:%M", errors="coerce")
                    if parsed_local.isna().any():
                        parsed_local = df_std["timestamp"]
                    try:
                        df_std["ts_utc"] = parsed_local.dt.tz_localize(
                            "Europe/Berlin", ambiguous="infer", nonexistent="shift_forward"
                        ).dt.tz_convert("UTC")
                    except Exception:
                        df_std["ts_utc"] = parsed_local.dt.tz_localize(
                            "Europe/Berlin", ambiguous=True, nonexistent="shift_forward"
                        ).dt.tz_convert("UTC")
                    df_std["source_tz"] = "Europe/Berlin"
            num_cols = [c for c in df_std.columns if c not in {"time", "timestamp", "ts_utc", "step_index", "source_tz", *META_FLAGS}]
            df_std = _cast_numeric_cols(df_std, num_cols)
            target = prof_dir / f"{stem}.parquet"
        else:
            for id_col in SIMBENCH_STRING_ID_COLS:
                if id_col in df_std.columns:
                    df_std[id_col] = df_std[id_col].astype(str)
            num_cols = [c for c in df_std.columns if c in SIMBENCH_NUMERIC_COLS]
            df_std = _cast_numeric_cols(df_std, num_cols)
            target = sb_dir / f"{stem}.parquet"

        rows = _write_silver_parquet(df_std, target)
        lineage.append(
            {
                "silver_path": target.relative_to(config.project_root).as_posix(),
                "source_files": [rel],
                "row_count": rows,
                "column_count": len(df_std.columns),
                "column_lineage": col_map,
            }
        )


def run_milestone6_7(
    project_root: Path | None = None,
    config_path: Path | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
    pipeline_run_id: str | None = None,
) -> dict[str, object]:
    """Execute Milestone 6 standardization & Milestone 7 Silver Parquet generation."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone6_7", log_file=config.silver_log)
    registry = SQLiteDatasetRegistry(config.registry_db)
    ctx = load_standardization_context(config.unit_mappings_yaml, config.geography_dict_yaml)

    started_at = _utc_now()
    records = registry.fetch_ingested_records()
    if not records and config.dataset_version != "v1":
        v1_cfg = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version="v1")
        if v1_cfg.registry_db.exists():
            records = SQLiteDatasetRegistry(v1_cfg.registry_db, read_only=True).fetch_ingested_records()
    if not records:
        raise RuntimeError("No ingested records found. Run Milestones 2 and 5 first.")

    by_family: dict[str, list[dict[str, object]]] = defaultdict(list)
    for rec in records:
        by_family[str(rec["dataset_family"])].append(rec)

    lineage: list[dict[str, Any]] = []
    _build_demand_silver(config, ctx, by_family["demand"], lineage)
    _build_weather_silver(config, ctx, by_family["weather"], lineage)
    _build_battery_silver(config, ctx, by_family["battery"], lineage)
    _build_diesel_and_generation_silver(config, ctx, by_family["diesel"], by_family["generation"], lineage)
    _build_equipment_silver(
        config,
        ctx,
        by_family["solar_equipment"] + by_family["wind_equipment"] + by_family["diesel_equipment"],
        lineage,
    )
    _build_simbench_silver(config, ctx, by_family["simbench"], lineage)

    from data_platform.transformations.silver_v5_extensions import build_v5_extension_silvers

    build_v5_extension_silvers(config, ctx, by_family, lineage)

    completed_at = _utc_now()
    total_rows = sum(int(item["row_count"]) for item in lineage)
    lineage_payload = {
        "generated_at": completed_at,
        "dataset_version": config.dataset_version,
        "pipeline_run_id": pipeline_run_id,
        "standard_units": ctx.standard_units,
        "silver_outputs_count": len(lineage),
        "total_silver_rows": total_rows,
        "outputs": lineage,
    }
    config.silver_lineage_json.parent.mkdir(parents=True, exist_ok=True)
    config.silver_lineage_json.write_text(json.dumps(lineage_payload, indent=2), encoding="utf-8")
    config.silver_report_json.write_text(json.dumps(lineage_payload, indent=2), encoding="utf-8")

    should_sync, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if should_sync:
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone6_7_standardization_and_silver",
            started_at=started_at,
            completed_at=completed_at,
            status="success",
            summary={
                "silver_outputs_count": len(lineage),
                "total_silver_rows": total_rows,
            },
            required=pg_required,
        )

    logger.info(
        "milestone6_7_completed pg_run_id=%s silver_outputs=%d total_rows=%d",
        pg_run_id,
        len(lineage),
        total_rows,
    )
    return {
        "pg_run_id": pg_run_id,
        "silver_outputs_count": len(lineage),
        "total_silver_rows": total_rows,
        "outputs": [item["silver_path"] for item in lineage],
    }
