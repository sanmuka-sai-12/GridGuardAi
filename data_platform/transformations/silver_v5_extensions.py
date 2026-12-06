"""Domain Silver builders for GridGuard AI v5 new dataset families."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Callable

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.config import PipelineConfig, bronze_relative_subpath, is_version_at_least
from data_platform.standardization.normalizer import (
    StandardizationContext,
    normalize_snake_case,
    standardize_state_name,
)


V5_NEW_FAMILIES = (
    "battery_external",
    "diesel_equipment_external",
    "wind_equipment_external",
    "generation_external",
    "distribution_network",
    "grid_sentinel",
    "smart_meter",
    "substation_load",
    "grid_outage",
    "weather_external",
)


def _cleaned_path(config: PipelineConfig, rec: dict[str, object]) -> Path:
    rec_map = dict(rec)
    bronze_rel = str(rec_map.get("bronze_output_path") or rec_map["relative_path"])
    sub_parts = bronze_relative_subpath(config, bronze_rel)
    return config.cleaned_dir.joinpath(*sub_parts)


def _write_parquet(df: pd.DataFrame, out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for col in df.columns:
        if df[col].dtype == object or str(df[col].dtype) == "str":
            df[col] = df[col].where(df[col].notna(), None)
    tbl = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(tbl, out_path, compression="snappy")
    return len(df)


def _cast_floats(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    out = df.copy()
    for c in cols:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce").astype("float64")
    return out


def _normalize_unique_columns(columns: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out: list[str] = []
    for raw in columns:
        base = normalize_snake_case(str(raw)) or "col"
        cnt = seen.get(base, 0)
        seen[base] = cnt + 1
        out.append(base if cnt == 0 else f"{base}_{cnt}")
    return out


def _stream_transform_to_parquet(
    config: PipelineConfig,
    records: list[dict[str, object]],
    out_path: Path,
    transform_batch: Callable[[pd.DataFrame, dict[str, object]], pd.DataFrame],
    schema: pa.Schema,
    batch_size: int = 250_000,
) -> tuple[int, list[str]]:
    """Stream cleaned Bronze Parquets into one typed Silver Parquet without loading everything in RAM."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    total_rows = 0
    sources: list[str] = []
    writer = pq.ParquetWriter(out_path, schema, compression="snappy")
    try:
        for rec in records:
            p = _cleaned_path(config, rec)
            if not p.exists():
                continue
            sources.append(str(rec["relative_path"]))
            pf = pq.ParquetFile(p)
            for batch in pf.iter_batches(batch_size=batch_size):
                pdf = batch.to_pandas()
                if pdf.empty:
                    continue
                out_df = transform_batch(pdf, rec)
                if out_df.empty:
                    continue
                for f in schema:
                    if f.name not in out_df.columns:
                        out_df[f.name] = None
                out_df = out_df[[f.name for f in schema]]
                for f in schema:
                    if pa.types.is_string(f.type):
                        out_df[f.name] = out_df[f.name].where(out_df[f.name].notna(), None).astype(object)
                tbl = pa.Table.from_pandas(out_df, schema=schema, preserve_index=False, safe=False)
                writer.write_table(tbl)
                total_rows += len(out_df)
    finally:
        writer.close()
    return total_rows, sources


def _record_lineage(
    lineage: list[dict[str, Any]],
    config: PipelineConfig,
    target: Path,
    sources: list[str],
    rows: int,
    cols: int,
    notes: str,
) -> None:
    lineage.append(
        {
            "silver_path": target.relative_to(config.project_root).as_posix(),
            "source_files": sources,
            "row_count": rows,
            "column_count": cols,
            "notes": notes,
        }
    )


def _build_battery_external_silver(
    config: PipelineConfig,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    out_dir = config.silver_dir / "battery_external"
    alt_records: list[dict[str, object]] = []

    for rec in records:
        p = _cleaned_path(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        low = rel.lower()

        if "event_features" in low:
            df = pq.read_table(p).to_pandas()
            df.columns = _normalize_unique_columns(list(df.columns))
            is_v5_1 = is_version_at_least(config.dataset_version, 5, 1)
            str_cols = {"battery", "event_type", "date", "start_abs_time", "end_abs_time"}
            df = _cast_floats(df, [c for c in df.columns if c not in str_cols])
            if is_v5_1:
                df["start_abs_time_s"] = pd.to_numeric(df.get("start_abs_time"), errors="coerce").astype("float64")
                df["end_abs_time_s"] = pd.to_numeric(df.get("end_abs_time"), errors="coerce").astype("float64")
                df["event_timestamp"] = pd.to_datetime(df.get("date"), format="%d-%b-%Y %H:%M:%S", errors="coerce")
                df["cell_group_id"] = df["battery"].astype(str)
                df = df.sort_values(["battery", "start_abs_time_s"], kind="mergesort").reset_index(drop=True)
            df["source_file"] = str(rec["file_name"])
            df["dataset_version"] = config.dataset_version
            target = out_dir / "zenodo_event_features.parquet"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), "Zenodo RW9-RW11 event features")

            if is_v5_1:
                leak_drop = [c for c in ("assigned_checkpoint_cycle", "label_charge_count", "start_abs_time", "end_abs_time", "date") if c in df.columns]
                clean_df = df.drop(columns=leak_drop).copy()
                clean_df["is_initial_capacity_available_at_prediction_time"] = False
                clean_target = out_dir / "zenodo_event_features_clean.parquet"
                c_rows = _write_parquet(clean_df, clean_target)
                _record_lineage(
                    lineage,
                    config,
                    clean_target,
                    [rel],
                    c_rows,
                    len(clean_df.columns),
                    "Zenodo RW9-RW11 leakage-free event features (parsed timestamps, checkpoint/cycle counters removed, cell-grouped)",
                )
        elif "reference_discharge_capacity" in low:
            df = pq.read_table(p).to_pandas()
            df.columns = _normalize_unique_columns(list(df.columns))
            df = _cast_floats(df, ["step_index", "capacity_ah"])
            df["source_file"] = str(rec["file_name"])
            df["dataset_version"] = config.dataset_version
            target = out_dir / "zenodo_reference_capacity.parquet"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), "Zenodo RW9-RW11 reference discharge capacity")
        elif "qc_issues" in low:
            df = pq.read_table(p).to_pandas()
            df.columns = _normalize_unique_columns(list(df.columns))
            df["source_file"] = pd.Series(dtype="object")
            df["dataset_version"] = pd.Series(dtype="object")
            target = out_dir / "zenodo_qc_issues.parquet"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), "Zenodo RW9-RW11 QC issues (empty log preserved)")
        else:
            alt_records.append(rec)

    if alt_records:
        alt_records_sorted = sorted(alt_records, key=lambda r: str(r["relative_path"]))
        alt_schema = pa.schema(
            [
                pa.field("battery_group", pa.string()),
                pa.field("battery_id", pa.string()),
                pa.field("start_time_raw", pa.string()),
                pa.field("start_timestamp", pa.timestamp("us")),
                pa.field("time_s", pa.float64()),
                pa.field("mode", pa.float64()),
                pa.field("voltage_charger_v", pa.float64()),
                pa.field("temperature_battery_c", pa.float64()),
                pa.field("voltage_load_v", pa.float64()),
                pa.field("current_load_a", pa.float64()),
                pa.field("temperature_mosfet_c", pa.float64()),
                pa.field("temperature_resistor_c", pa.float64()),
                pa.field("mission_type", pa.float64()),
                pa.field("source_file", pa.string()),
                pa.field("dataset_version", pa.string()),
            ]
        )

        summary_stats: dict[tuple[str, str], dict[str, Any]] = {}

        def _transform_alt(pdf: pd.DataFrame, rec: dict[str, object]) -> pd.DataFrame:
            rel_s = str(rec["relative_path"]).lower()
            if "recommissioned" in rel_s:
                grp = "recommissioned"
            elif "second_life" in rel_s:
                grp = "second_life"
            else:
                grp = "regular_alt"
            bat_id = Path(str(rec["file_name"])).stem
            src_name = str(rec["file_name"])

            raw_ts = pdf["start_time"].astype(str) if "start_time" in pdf.columns else pd.Series([""] * len(pdf))
            parsed_ts = pd.to_datetime(raw_ts, format="mixed", errors="coerce")

            out = pd.DataFrame(
                {
                    "battery_group": grp,
                    "battery_id": bat_id,
                    "start_time_raw": raw_ts,
                    "start_timestamp": parsed_ts,
                    "time_s": pd.to_numeric(pdf.get("time"), errors="coerce").astype("float64"),
                    "mode": pd.to_numeric(pdf.get("mode"), errors="coerce").astype("float64"),
                    "voltage_charger_v": pd.to_numeric(pdf.get("voltage_charger"), errors="coerce").astype("float64"),
                    "temperature_battery_c": pd.to_numeric(pdf.get("temperature_battery"), errors="coerce").astype("float64"),
                    "voltage_load_v": pd.to_numeric(pdf.get("voltage_load"), errors="coerce").astype("float64"),
                    "current_load_a": pd.to_numeric(pdf.get("current_load"), errors="coerce").astype("float64"),
                    "temperature_mosfet_c": pd.to_numeric(pdf.get("temperature_mosfet"), errors="coerce").astype("float64"),
                    "temperature_resistor_c": pd.to_numeric(pdf.get("temperature_resistor"), errors="coerce").astype("float64"),
                    "mission_type": pd.to_numeric(pdf.get("mission_type"), errors="coerce").astype("float64"),
                    "source_file": src_name,
                    "dataset_version": config.dataset_version,
                }
            )

            key = (grp, bat_id)
            st = summary_stats.setdefault(
                key,
                {
                    "battery_group": grp,
                    "battery_id": bat_id,
                    "row_count": 0,
                    "min_time_s": None,
                    "max_time_s": None,
                    "max_temp_battery_c": None,
                    "min_voltage_load_v": None,
                    "max_voltage_load_v": None,
                    "source_file": src_name,
                    "dataset_version": config.dataset_version,
                },
            )
            st["row_count"] += len(out)
            tmin = out["time_s"].min(skipna=True)
            tmax = out["time_s"].max(skipna=True)
            btmax = out["temperature_battery_c"].max(skipna=True)
            vmin = out["voltage_load_v"].min(skipna=True)
            vmax = out["voltage_load_v"].max(skipna=True)
            if pd.notna(tmin):
                st["min_time_s"] = float(tmin) if st["min_time_s"] is None else min(st["min_time_s"], float(tmin))
            if pd.notna(tmax):
                st["max_time_s"] = float(tmax) if st["max_time_s"] is None else max(st["max_time_s"], float(tmax))
            if pd.notna(btmax):
                st["max_temp_battery_c"] = float(btmax) if st["max_temp_battery_c"] is None else max(st["max_temp_battery_c"], float(btmax))
            if pd.notna(vmin):
                st["min_voltage_load_v"] = float(vmin) if st["min_voltage_load_v"] is None else min(st["min_voltage_load_v"], float(vmin))
            if pd.notna(vmax):
                st["max_voltage_load_v"] = float(vmax) if st["max_voltage_load_v"] is None else max(st["max_voltage_load_v"], float(vmax))
            return out

        target = out_dir / "battery_alt_observations.parquet"
        rows, sources = _stream_transform_to_parquet(
            config=config,
            records=alt_records_sorted,
            out_path=target,
            transform_batch=_transform_alt,
            schema=alt_schema,
        )
        _record_lineage(lineage, config, target, sources, rows, len(alt_schema), "Streaming unified Accelerated Life Testing battery dataset (26 packs)")

        summary_df = pd.DataFrame(list(summary_stats.values())).sort_values(["battery_group", "battery_id"]).reset_index(drop=True)
        summary_target = out_dir / "battery_alt_pack_summary.parquet"
        s_rows = _write_parquet(summary_df, summary_target)
        _record_lineage(lineage, config, summary_target, sources, s_rows, len(summary_df.columns), "Per-pack ALT lifecycle summary")

        if is_version_at_least(config.dataset_version, 5, 1) and target.exists():
            seg_target = out_dir / "battery_alt_discharge_segments.parquet"
            seg_target_esc = seg_target.as_posix().replace("'", "''")
            obs_esc = target.as_posix().replace("'", "''")
            con = duckdb.connect(database=":memory:")
            try:
                seg_q = f"""
                    WITH d AS (
                        SELECT
                            battery_group,
                            battery_id,
                            start_timestamp,
                            time_s,
                            voltage_charger_v,
                            voltage_load_v,
                            current_load_a,
                            temperature_battery_c,
                            mission_type,
                            LAG(time_s) OVER (PARTITION BY battery_group, battery_id, start_timestamp ORDER BY time_s) AS prev_time_s
                        FROM read_parquet('{obs_esc}')
                        WHERE mode = -1.0 AND current_load_a IS NOT NULL AND current_load_a >= 0.0
                    ),
                    step_marked AS (
                        SELECT
                            *,
                            CASE
                                WHEN prev_time_s IS NULL OR (time_s - prev_time_s) <= 0.0 OR (time_s - prev_time_s) > 60.0 THEN 1
                                ELSE 0
                            END AS is_new_seg,
                            CASE
                                WHEN prev_time_s IS NOT NULL AND (time_s - prev_time_s) > 0.0 AND (time_s - prev_time_s) <= 60.0
                                THEN (time_s - prev_time_s)
                                ELSE 0.0
                            END AS dt_s
                        FROM d
                    ),
                    numbered AS (
                        SELECT
                            *,
                            SUM(is_new_seg) OVER (PARTITION BY battery_group, battery_id, start_timestamp ORDER BY time_s) AS discharge_seg_idx
                        FROM step_marked
                    )
                    SELECT
                        battery_group,
                        battery_id,
                        start_timestamp,
                        discharge_seg_idx,
                        COUNT(*) AS segment_rows,
                        MIN(time_s) AS start_time_s,
                        MAX(time_s) AS end_time_s,
                        MAX(time_s) - MIN(time_s) AS duration_s,
                        SUM(dt_s) AS integrated_dt_s,
                        SUM(current_load_a * dt_s / 3600.0) AS integrated_discharge_ah,
                        ARG_MIN(voltage_load_v, time_s) AS v_load_start_v,
                        ARG_MAX(voltage_load_v, time_s) AS v_load_end_v,
                        MIN(voltage_load_v) AS min_voltage_load_v,
                        MAX(temperature_battery_c) AS max_temp_battery_c,
                        AVG(current_load_a) AS mean_current_a,
                        MAX(current_load_a) AS max_current_a,
                        MIN(current_load_a) AS min_current_a,
                        ANY_VALUE(mission_type) AS mission_type,
                        (ANY_VALUE(mission_type) = 0.0) AS is_reference_2_5a_discharge,
                        ((MAX(time_s) - MIN(time_s)) >= 300.0 AND MIN(voltage_load_v) <= 6.2 AND MIN(current_load_a) >= 0.0) AS is_complete_discharge_segment,
                        FALSE AS has_verified_soh_label,
                        '{config.dataset_version}' AS dataset_version
                    FROM numbered
                    GROUP BY battery_group, battery_id, start_timestamp, discharge_seg_idx
                    ORDER BY battery_group, battery_id, start_timestamp, discharge_seg_idx
                """
                con.execute(f"COPY ({seg_q}) TO '{seg_target_esc}' (FORMAT PARQUET, COMPRESSION SNAPPY)")
                seg_rows = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{seg_target_esc}')").fetchone()[0])
                seg_cols = len(con.execute(f"DESCRIBE SELECT * FROM read_parquet('{seg_target_esc}')").fetchall())
            finally:
                con.close()
            _record_lineage(
                lineage,
                config,
                seg_target,
                sources,
                seg_rows,
                seg_cols,
                "UCF ALT continuous mode=-1 discharge segments with current integration Ah diagnostics (unsupervised/experimental; no fabricated SOH label)",
            )


def _build_diesel_equipment_external_silver(
    config: PipelineConfig,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    frames: list[pd.DataFrame] = []
    sources: list[str] = []
    for rec in records:
        p = _cleaned_path(config, rec)
        if not p.exists():
            continue
        df = pq.read_table(p).to_pandas()
        df["model_name"] = "Cat C7.1"
        df["source_file"] = str(rec["file_name"])
        df["dataset_version"] = config.dataset_version
        frames.append(df)
        sources.append(str(rec["relative_path"]))
    if frames:
        all_df = pd.concat(frames, ignore_index=True)
        target = config.silver_dir / "equipment_external" / "diesel_c71_datasheet_pages.parquet"
        rows = _write_parquet(all_df, target)
        _record_lineage(lineage, config, target, sources, rows, len(all_df.columns), "Cat C7.1 additional PDF datasheet pages")


def _build_wind_equipment_external_silver(
    config: PipelineConfig,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    frames: list[pd.DataFrame] = []
    sources: list[str] = []
    rename_map = {
        "Wind Speed [m/s]": "wind_speed_ms",
        "Power [kW]": "power_kw",
        "Power [-]": "power_normalized",
        "Cp [-]": "cp",
        "Thrust [kN]": "thrust_kn",
        "Ct [-]": "ct",
    }
    expected_num = ["wind_speed_ms", "power_kw", "power_normalized", "cp", "thrust_kn", "ct"]

    for rec in sorted(records, key=lambda r: str(r["relative_path"])):
        p = _cleaned_path(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        parts = Path(rel).parts
        t_class = "Unknown"
        for cand in ("Distributed", "Offshore", "Onshore"):
            if cand in parts:
                t_class = cand
                break
        df = pq.read_table(p).to_pandas()
        keep_raw = [c for c in rename_map if c in df.columns]
        if not keep_raw:
            continue
        df = df[keep_raw].rename(columns=rename_map)
        for c in expected_num:
            if c not in df.columns:
                df[c] = pd.Series([None] * len(df), dtype="float64")
        df = _cast_floats(df, expected_num)
        df["turbine_class"] = t_class
        df["turbine_model"] = Path(str(rec["file_name"])).stem
        df["is_normalized"] = df["power_normalized"].notna() & df["power_kw"].isna()
        df["source_file"] = str(rec["file_name"])
        df["dataset_version"] = config.dataset_version
        frames.append(df[["turbine_class", "turbine_model", *expected_num, "is_normalized", "source_file", "dataset_version"]])
        sources.append(rel)

    if frames:
        all_df = pd.concat(frames, ignore_index=True)
        target = config.silver_dir / "equipment_external" / "nrel_turbine_power_curves.parquet"
        rows = _write_parquet(all_df, target)
        _record_lineage(lineage, config, target, sources, rows, len(all_df.columns), f"Unified NREL turbine power curves ({len(sources)} models)")


def _build_generation_external_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    out_dir = config.silver_dir / "india" / "generation_external"
    for rec in records:
        p = _cleaned_path(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        low = rel.lower()
        df = pq.read_table(p).to_pandas()

        if "installed-by-state" in low:
            rename_map = {
                "State/Territory": "state_raw",
                "Biomass (MW)": "biomass_mw",
                "Small hydro (MW)": "small_hydro_mw",
                "Large hydro (MW)": "large_hydro_mw",
                "Wind (MW)": "wind_mw",
                "Solar (MW)": "solar_mw",
                "Total": "total_mw",
                "Solar (% on grid)": "solar_on_grid_pct",
                "Solar (% rooftop)": "solar_rooftop_pct",
            }
            df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})
            df["state_raw"] = df["state_raw"].astype(str).str.replace("\xa0", " ", regex=False).str.strip()
            df["state"] = standardize_state_name(df["state_raw"], ctx.state_aliases)
            num_cols = [v for v in rename_map.values() if v != "state_raw" and v in df.columns]
            df = _cast_floats(df, num_cols)
            df["dataset_version"] = config.dataset_version
            target = out_dir / "state_installed_re_capacity_oct2022.parquet"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), "CEA/MNRE statewise RE installed capacity Oct 2022")
        else:
            rename_map = {
                "Date": "date",
                "NR": "nr_mu",
                "WR": "wr_mu",
                "SR": "sr_mu",
                "ER": "er_mu",
                "NER": "ner_mu",
                "Total": "total_mu",
            }
            df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df = _cast_floats(df, ["nr_mu", "wr_mu", "sr_mu", "er_mu", "ner_mu", "total_mu"])
            df["dataset_version"] = config.dataset_version
            if "solar_daily" in low:
                target = out_dir / "posoco_solar_daily_regional_mu.parquet"
                note = "POSOCO/Grid-India daily regional solar generation (MU)"
            else:
                target = out_dir / "posoco_wind_daily_regional_mu.parquet"
                note = "POSOCO/Grid-India daily regional wind generation (MU)"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), note)


def _build_distribution_network_silver(
    config: PipelineConfig,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    out_dir = config.silver_dir / "india" / "distribution_network"
    branch_frames: list[pd.DataFrame] = []
    branch_sources: list[str] = []

    single_targets = {
        "disttf": ("dist_752_transformers.parquet", ["node_id", "p", "q", "i"], "752-node system distribution transformers"),
        "sample_input": ("dist_752_sample_inputs.parquet", ["nd_id", "p_inj", "q_inj", "v_mag", "v_angle"], "752-node power-flow sample inputs"),
        "sample_output": ("dist_752_sample_outputs.parquet", ["nd_id", "v_mag_pred", "v_mag_lower", "v_mag_upper"], "752-node voltage prediction outputs"),
        "sample_topology": ("dist_752_sample_topology.parquet", ["from_nd_id", "to_nd_id", "y_real", "y_imag"], "752-node admittance topology edges"),
        "sample_edge_mask": ("dist_752_sample_edge_mask.parquet", ["edge_id", "edge_mask"], "752-node edge mask"),
    }

    for rec in sorted(records, key=lambda r: str(r["relative_path"])):
        p = _cleaned_path(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        low = rel.lower()
        df = pq.read_table(p).to_pandas()
        df.columns = _normalize_unique_columns(list(df.columns))

        if "branch_" in low:
            m = re.search(r"branch_(f\d+)", low)
            df["feeder_id"] = m.group(1).upper() if m else Path(rel).stem
            num_cols = [c for c in df.columns if c not in {"feeder_id", "switch", "switch_state", "type"}]
            df = _cast_floats(df, num_cols)
            df["dataset_version"] = config.dataset_version
            branch_frames.append(df)
            branch_sources.append(rel)
            continue

        for key, (fname, num_cols, note) in single_targets.items():
            if key in low:
                df = _cast_floats(df, num_cols)
                df["dataset_version"] = config.dataset_version
                target = out_dir / fname
                rows = _write_parquet(df, target)
                _record_lineage(lineage, config, target, [rel], rows, len(df.columns), note)
                break

    if branch_frames:
        all_branches = pd.concat(branch_frames, ignore_index=True)
        target = out_dir / "dist_752_feeder_branches.parquet"
        rows = _write_parquet(all_branches, target)
        _record_lineage(lineage, config, target, branch_sources, rows, len(all_branches.columns), "752-node feeder branches (F02, F09, F14, F31)")

    if is_version_at_least(config.dataset_version, 5, 1):
        try:
            tf_p = out_dir / "dist_752_transformers.parquet"
            si_p = out_dir / "dist_752_sample_inputs.parquet"
            st_p = out_dir / "dist_752_sample_topology.parquet"
            br_p = out_dir / "dist_752_feeder_branches.parquet"
            em_p = out_dir / "dist_752_sample_edge_mask.parquet"
            audit_payload: dict[str, Any] = {
                "dataset_version": config.dataset_version,
                "temporal_timestamps_present": 0,
                "ml_forecasting_suitable": False,
                "simulation_reference_only": True,
            }
            if tf_p.exists() and br_p.exists():
                tf_ids = set(pd.to_numeric(pq.read_table(tf_p, columns=["node_id"]).to_pandas()["node_id"], errors="coerce").dropna().astype(int))
                br_df = pq.read_table(br_p, columns=["f_node", "t_node"]).to_pandas()
                br_ids = set(pd.to_numeric(br_df["f_node"], errors="coerce").dropna().astype(int)) | set(pd.to_numeric(br_df["t_node"], errors="coerce").dropna().astype(int))
                audit_payload["dist_tf_nodes"] = len(tf_ids)
                audit_payload["feeder_branch_nodes"] = len(br_ids)
                audit_payload["dist_tf_in_feeder_branches"] = len(tf_ids & br_ids)
            if st_p.exists() and si_p.exists():
                si_ids = set(pd.to_numeric(pq.read_table(si_p, columns=["nd_id"]).to_pandas()["nd_id"], errors="coerce").dropna().astype(int))
                st_df = pq.read_table(st_p, columns=["from_nd_id", "to_nd_id"]).to_pandas()
                st_ids = set(pd.to_numeric(st_df["from_nd_id"], errors="coerce").dropna().astype(int)) | set(pd.to_numeric(st_df["to_nd_id"], errors="coerce").dropna().astype(int))
                audit_payload["sample_input_nodes"] = len(si_ids)
                audit_payload["sample_topology_nodes"] = len(st_ids)
                if tf_p.exists():
                    audit_payload["dist_tf_in_sample_topology"] = len(tf_ids & st_ids)
                if br_p.exists():
                    audit_payload["feeder_branch_in_sample_input"] = len(br_ids & si_ids)
            if em_p.exists():
                em_vals = pq.read_table(em_p, columns=["edge_mask"]).to_pandas()["edge_mask"].value_counts(dropna=False).to_dict()
                audit_payload["edge_mask_distribution"] = {str(k): int(v) for k, v in em_vals.items()}
            config.quality_reports_dir.mkdir(parents=True, exist_ok=True)
            (config.quality_reports_dir / "dist_752_subsystem_alignment_audit.json").write_text(json.dumps(audit_payload, indent=2), encoding="utf-8")
        except Exception:
            pass


def _build_grid_sentinel_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    out_dir = config.silver_dir / "india" / "grid_sentinel"
    dict_frames: list[pd.DataFrame] = []
    dict_sources: list[str] = []

    for rec in sorted(records, key=lambda r: str(r["relative_path"])):
        p = _cleaned_path(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        low = rel.lower()
        df = pq.read_table(p).to_pandas()
        df.columns = _normalize_unique_columns(list(df.columns))

        if "data_dictionary" in low:
            df["dictionary_sheet"] = str(rec.get("sheet_name") or "")
            df["dataset_version"] = config.dataset_version
            dict_frames.append(df)
            dict_sources.append(f"{rel}::{rec.get('sheet_name') or ''}")
        elif "study1_daily" in low:
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df = _cast_floats(df, [c for c in df.columns if c != "date"])
            df["dataset_version"] = config.dataset_version
            target = out_dir / "grid_sentinel_study1_daily.parquet"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), "Grid Sentinel daily PSP operational telemetry")
        elif "study1_hourly" in low:
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
            df = _cast_floats(df, [c for c in df.columns if c not in {"date", "datetime"}])
            df["dataset_version"] = config.dataset_version
            target = out_dir / "grid_sentinel_study1_hourly.parquet"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), "Grid Sentinel hourly regional demand & daily PSP join")
            if is_version_at_least(config.dataset_version, 5, 1):
                allowed_hourly = [
                    c for c in (
                        "datetime", "date", "national_hourly_demand",
                        "northern_region_hourly_demand", "western_region_hourly_demand",
                        "eastern_region_hourly_demand", "southern_region_hourly_demand",
                        "north_eastern_region_hourly_demand",
                    ) if c in df.columns
                ]
                blocked_daily = [c for c in df.columns if c not in set(allowed_hourly) | {"dataset_version"}]
                clean_h = df[allowed_hourly].copy()
                clean_h["source_tz"] = "IST_empirical_aligned"
                clean_h["quality_flag"] = "valid_contemporaneous_hourly"
                clean_h["dataset_version"] = config.dataset_version
                clean_target = out_dir / "grid_sentinel_hourly_clean.parquet"
                ch_rows = _write_parquet(clean_h, clean_target)
                _record_lineage(
                    lineage,
                    config,
                    clean_target,
                    [rel],
                    ch_rows,
                    len(clean_h.columns),
                    f"Leakage-free Grid Sentinel hourly demand ({len(blocked_daily)} repeated daily columns removed)",
                )
                config.quality_reports_dir.mkdir(parents=True, exist_ok=True)
                (config.quality_reports_dir / "grid_sentinel_hourly_leakage_classification.json").write_text(
                    json.dumps(
                        {
                            "dataset_version": config.dataset_version,
                            "allowed_hourly_columns": allowed_hourly,
                            "blocked_daily_summary_columns_count": len(blocked_daily),
                            "blocked_daily_summary_columns": blocked_daily,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
        elif "study2_scada" in low:
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            dt_str = df["date"].dt.strftime("%Y-%m-%d").fillna("") + " " + df["time"].astype(str)
            df["timestamp"] = pd.to_datetime(dt_str, errors="coerce")
            time_like = {"date", "time", "timestamp"} | {c for c in df.columns if c.startswith("time_max_")}
            df = _cast_floats(df, [c for c in df.columns if c not in time_like])
            df["dataset_version"] = config.dataset_version
            target = out_dir / "grid_sentinel_study2_scada.parquet"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), "Grid Sentinel 15-min SCADA telemetry & storage dispatch")
            if is_version_at_least(config.dataset_version, 5, 1):
                drop_daily_scada = {c for c in df.columns if c.startswith("time_max_demand_met_")}
                keep_scada = [
                    c for c in df.columns
                    if c not in drop_daily_scada | {"missing_fields_count", "is_business_key_duplicate", "outlier_flag"}
                ]
                sc_clean = df[keep_scada].copy()
                # Gate PSP storage columns strictly to post-2026-06-01 when SCADA storage telemetry begins
                psp_valid = sc_clean["timestamp"] >= pd.Timestamp("2026-06-01")
                for psp_col in ("storage_demand_mw", "storage_gen_mw"):
                    if psp_col in sc_clean.columns:
                        sc_clean[psp_col] = sc_clean[psp_col].where(psp_valid, np.nan)
                sc_clean["psp_storage_available"] = (psp_valid & sc_clean.get("storage_demand_mw", pd.Series(np.nan, index=sc_clean.index)).notna()).astype(bool)
                fq = pd.to_numeric(sc_clean.get("freq_hz"), errors="coerce")
                sc_clean["quality_flag"] = np.where(
                    fq.isna(),
                    "null_frequency",
                    np.where((fq < 49.0) | (fq > 51.0), "frequency_out_of_bounds", "valid"),
                )
                sc_clean["frequency_hz"] = fq
                sc_clean["dataset_version"] = config.dataset_version
                sc_target = out_dir / "grid_sentinel_scada_clean.parquet"
                sc_rows = _write_parquet(sc_clean, sc_target)
                _record_lineage(
                    lineage,
                    config,
                    sc_target,
                    [rel],
                    sc_rows,
                    len(sc_clean.columns),
                    "Leakage-free Grid Sentinel 15-min SCADA (daily time_max_demand_met_* stripped, PSP gated post-2026-06-01)",
                )
        elif "study3_states" in low:
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df["state_raw"] = df["state"].astype(str)
            df["state"] = standardize_state_name(df["state_raw"], ctx.state_aliases)
            if is_version_at_least(config.dataset_version, 5, 1):
                enclaves = {"Amnsil", "Balco", "Damodar Valley Corporation", "Dnhddpdcl", "Ril Jamnagar"}
                df["entity_type"] = np.where(df["state_raw"].isin(enclaves), "industrial_utility_enclave", "state_or_ut")
            df = _cast_floats(df, [c for c in df.columns if c not in {"date", "region", "state", "state_raw", "entity_type"}])
            df["dataset_version"] = config.dataset_version
            target = out_dir / "grid_sentinel_study3_states.parquet"
            rows = _write_parquet(df, target)
            _record_lineage(lineage, config, target, [rel], rows, len(df.columns), "Grid Sentinel daily state-level demand & ACE")

    if dict_frames:
        dict_all = pd.concat(dict_frames, ignore_index=True)
        for col in dict_all.columns:
            dict_all[col] = dict_all[col].where(dict_all[col].notna(), None).astype(object)
        target = out_dir / "grid_sentinel_data_dictionary.parquet"
        rows = _write_parquet(dict_all, target)
        _record_lineage(lineage, config, target, dict_sources, rows, len(dict_all.columns), "Grid Sentinel multi-sheet data dictionary")


def _build_smart_meter_silver(
    config: PipelineConfig,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    out_dir = config.silver_dir / "india" / "smart_meter"
    interval_recs: list[dict[str, object]] = []
    agg_frames: list[pd.DataFrame] = []
    agg_sources: list[str] = []

    for rec in sorted(records, key=lambda r: str(r["relative_path"])):
        rel = str(rec["relative_path"])
        fn = str(rec["file_name"])
        city = "Bareilly" if "bareilly" in fn.lower() else ("Mathura" if "mathura" in fn.lower() else "Unknown")
        if "aggregated" in fn.lower():
            p = _cleaned_path(config, rec)
            if not p.exists():
                continue
            df = pq.read_table(p).to_pandas()
            df_out = pd.DataFrame(
                {
                    "city": city,
                    "meter_id": df["meter"].astype(str),
                    "date": pd.to_datetime(df["Date"], errors="coerce"),
                    "energy_kwh": pd.to_numeric(df["t_kWh"], errors="coerce").astype("float64"),
                    "source_file": fn,
                    "dataset_version": config.dataset_version,
                }
            )
            agg_frames.append(df_out)
            agg_sources.append(rel)
        else:
            interval_recs.append(rec)

    if agg_frames:
        agg_all = pd.concat(agg_frames, ignore_index=True)
        target_agg = out_dir / "ceew_smart_meter_daily.parquet"
        rows_agg = _write_parquet(agg_all, target_agg)
        _record_lineage(lineage, config, target_agg, agg_sources, rows_agg, len(agg_all.columns), "CEEW daily aggregated smart meter energy (Bareilly & Mathura)")

    if interval_recs:
        sm_schema = pa.schema(
            [
                pa.field("city", pa.string()),
                pa.field("meter_id", pa.string()),
                pa.field("timestamp", pa.timestamp("us")),
                pa.field("energy_kwh", pa.float64()),
                pa.field("avg_voltage_v", pa.float64()),
                pa.field("avg_current_a", pa.float64()),
                pa.field("freq_hz", pa.float64()),
                pa.field("source_file", pa.string()),
                pa.field("dataset_version", pa.string()),
            ]
        )

        def _transform_sm(pdf: pd.DataFrame, rec: dict[str, object]) -> pd.DataFrame:
            fn = str(rec["file_name"])
            city = "Bareilly" if "bareilly" in fn.lower() else ("Mathura" if "mathura" in fn.lower() else "Unknown")
            return pd.DataFrame(
                {
                    "city": city,
                    "meter_id": pdf["meter"].astype(str),
                    "timestamp": pd.to_datetime(pdf["x_Timestamp"], errors="coerce"),
                    "energy_kwh": pd.to_numeric(pdf["t_kWh"], errors="coerce").astype("float64"),
                    "avg_voltage_v": pd.to_numeric(pdf["z_Avg Voltage (Volt)"], errors="coerce").astype("float64"),
                    "avg_current_a": pd.to_numeric(pdf["z_Avg Current (Amp)"], errors="coerce").astype("float64"),
                    "freq_hz": pd.to_numeric(pdf["y_Freq (Hz)"], errors="coerce").astype("float64"),
                    "source_file": fn,
                    "dataset_version": config.dataset_version,
                }
            )

        target_int = out_dir / "ceew_smart_meter_interval.parquet"
        rows_int, int_sources = _stream_transform_to_parquet(
            config=config,
            records=interval_recs,
            out_path=target_int,
            transform_batch=_transform_sm,
            schema=sm_schema,
        )
        _record_lineage(lineage, config, target_int, int_sources, rows_int, len(sm_schema), "Streaming CEEW 3-min smart meter interval telemetry (Bareilly & Mathura)")


def _build_substation_load_silver(
    config: PipelineConfig,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    out_dir = config.silver_dir / "india" / "substation_load"
    frames: list[pd.DataFrame] = []
    sources: list[str] = []

    is_v5_1 = is_version_at_least(config.dataset_version, 5, 1)
    for rec in records:
        p = _cleaned_path(config, rec)
        if not p.exists():
            continue
        df = pq.read_table(p).to_pandas()
        if is_v5_1:
            # Parse Excel serial dates (origin 1899-12-30) or ISO strings BEFORE any deduplication, then forward-fill 24h blocks.
            raw_date = df["DATE"]
            serial_num = pd.to_numeric(raw_date, errors="coerce")
            parsed_serial = pd.to_datetime(serial_num, unit="D", origin="1899-12-30", errors="coerce")
            parsed_iso = pd.to_datetime(raw_date, format="mixed", errors="coerce")
            date_series = parsed_serial.where(serial_num.notna(), parsed_iso).ffill()
        else:
            date_series = pd.to_datetime(df["DATE"], errors="coerce").ffill()
        hour_str = df["TIME"].astype(str).str.strip().str.replace("-", ":", regex=False)
        hour_num = pd.to_numeric(hour_str.str.split(":").str[0], errors="coerce")
        temp_f = pd.to_numeric(df["Temp (F)"], errors="coerce").astype("float64")
        voltage_kv = pd.to_numeric(df["VOLTAGE"], errors="coerce").astype("float64")
        current_a = pd.to_numeric(df["CURRENT"], errors="coerce").astype("float64")
        power_factor = pd.to_numeric(df["PF"], errors="coerce").astype("float64")
        power_kw = pd.to_numeric(df["POWER (KW)"], errors="coerce").astype("float64")
        raw_humidity = pd.to_numeric(df["Humidity (%)"], errors="coerce").astype("float64")
        f1 = pd.to_numeric(df["F1"] if "F1" in df.columns else pd.Series(np.nan, index=df.index), errors="coerce").astype("float64")
        f2 = pd.to_numeric(df["F2"] if "F2" in df.columns else pd.Series(np.nan, index=df.index), errors="coerce").astype("float64")
        f3 = pd.to_numeric(df["F3"] if "F3" in df.columns else pd.Series(np.nan, index=df.index), errors="coerce").astype("float64")
        f4 = pd.to_numeric(df["F4"] if "F4" in df.columns else pd.Series(np.nan, index=df.index), errors="coerce").astype("float64")

        payload: dict[str, Any] = {
            "substation_name": "Godishala 33/11kV",
            "date": date_series,
            "time_slot": df["TIME"].astype(str).str.strip(),
            "hour_of_day": hour_num.astype("float64"),
            "voltage_kv": voltage_kv,
            "current_a": current_a,
            "power_factor": power_factor,
            "power_kw": power_kw,
            "day_type": df['"WEEKEND/WEEKDAY"'].astype(str).str.strip() if '"WEEKEND/WEEKDAY"' in df.columns else None,
            "season": df["SEASON"].astype(str).str.strip() if "SEASON" in df.columns else None,
            "temp_f": temp_f,
            "temp_c": (temp_f - 32.0) * (5.0 / 9.0),
            "humidity_pct": raw_humidity.clip(lower=0.0, upper=100.0) if is_v5_1 else raw_humidity,
            "substation_shutdown": pd.to_numeric(df.get("Substation Shutdown"), errors="coerce").astype("float64"),
            "f1_load_kw": f1,
            "f2_load_kw": f2,
            "f3_load_kw": f3,
            "f4_load_kw": f4,
            "source_file": str(rec["file_name"]),
            "dataset_version": config.dataset_version,
        }
        if is_v5_1:
            ts_hour_ending = date_series + pd.to_timedelta(hour_num.fillna(0), unit="h")
            ts_hour_ending = ts_hour_ending.where(date_series.notna() & hour_num.notna(), pd.NaT)
            p_expected = np.sqrt(3.0) * voltage_kv * current_a * power_factor
            residual = (power_kw - p_expected).abs()
            qflag = np.where(
                raw_humidity > 100.0,
                "humidity_clamped_gt100",
                np.where(raw_humidity < 0.0, "humidity_clamped_lt0", "valid"),
            )
            payload.update(
                {
                    "timestamp": ts_hour_ending,
                    "hour": hour_num.astype("float64"),
                    "frequency_hz": np.nan,
                    "power_kw_expected": p_expected,
                    "power_physics_residual_kw": residual,
                    "raw_humidity_pct": raw_humidity,
                    "f1_is_populated": f1.notna(),
                    "f2_is_populated": f2.notna(),
                    "f3_is_populated": f3.notna(),
                    "f4_is_populated": f4.notna(),
                    "quality_flag": qflag,
                }
            )

        out = pd.DataFrame(payload)
        if is_v5_1:
            valid_ts = out["timestamp"].notna()
            out = pd.concat(
                [
                    out.loc[valid_ts].sort_values("timestamp", kind="mergesort").drop_duplicates(subset=["timestamp"], keep="first"),
                    out.loc[~valid_ts],
                ],
                ignore_index=True,
            )
        frames.append(out)
        sources.append(f"{rec['relative_path']}::{rec.get('sheet_name') or ''}")

    if frames:
        all_df = pd.concat(frames, ignore_index=True)
        target = out_dir / "godishala_33_11kv_hourly.parquet"
        rows = _write_parquet(all_df, target)
        _record_lineage(lineage, config, target, sources, rows, len(all_df.columns), "Godishala 33/11kV substation hourly load with forward-filled dates")


def _build_grid_outage_silver(
    config: PipelineConfig,
    ctx: StandardizationContext,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    out_dir = config.silver_dir / "india" / "grid_outage"
    is_v5_1 = is_version_at_least(config.dataset_version, 5, 1)
    schema_fields = [
        pa.field("record_id", pa.string()),
        pa.field("date", pa.timestamp("us")),
        pa.field("region", pa.string()),
        pa.field("state_raw", pa.string()),
        pa.field("state", pa.string()),
        pa.field("state_code", pa.string()),
        pa.field("sector", pa.string()),
        pa.field("station_type", pa.string()),
        pa.field("power_station", pa.string()),
        pa.field("power_station_unit", pa.string()),
        pa.field("outage_type", pa.string()),
        pa.field("monitored_capacity_mw", pa.float64()),
        pa.field("cap_under_outage_mw", pa.float64()),
        pa.field("outage_date", pa.timestamp("us")),
        pa.field("expected_sync_date", pa.timestamp("us")),
        pa.field("remarks", pa.string()),
        pa.field("dataset_version", pa.string()),
    ]
    if is_v5_1:
        schema_fields.extend([
            pa.field("is_domestic_india", pa.bool_()),
            pa.field("has_stale_sync_date", pa.bool_()),
        ])
    outage_schema = pa.schema(schema_fields)

    def _transform_outage(pdf: pd.DataFrame, _rec: dict[str, object]) -> pd.DataFrame:
        state_raw = pdf["state_name"].astype(str)
        reg = pdf["region"].astype(str)
        dt_parsed = pd.to_datetime(pdf["date"], errors="coerce")
        sync_parsed = pd.to_datetime(pdf["expected_sync_date"], errors="coerce")
        payload_out: dict[str, Any] = {
            "record_id": pdf["id"].astype(str),
            "date": dt_parsed,
            "region": reg,
            "state_raw": state_raw,
            "state": standardize_state_name(state_raw, ctx.state_aliases),
            "state_code": pdf["state_code"].astype(str),
            "sector": pdf["sector"].astype(str),
            "station_type": pdf["station_type"].astype(str),
            "power_station": pdf["power_station"].astype(str),
            "power_station_unit": pdf["power_station_unit"].astype(str),
            "outage_type": pdf["outage_type"].astype(str),
            "monitored_capacity_mw": pd.to_numeric(pdf["monitored_capacity"], errors="coerce").astype("float64"),
            "cap_under_outage_mw": pd.to_numeric(pdf["cap_under_outage"], errors="coerce").astype("float64"),
            "outage_date": pd.to_datetime(pdf["outage_date"], errors="coerce"),
            "expected_sync_date": sync_parsed,
            "remarks": pdf["remarks"].where(pdf["remarks"].notna(), None),
            "dataset_version": config.dataset_version,
        }
        if is_v5_1:
            payload_out["is_domestic_india"] = (~reg.str.lower().str.contains("bhutan", na=False)) & (~state_raw.str.lower().str.contains("bhutan", na=False))
            payload_out["has_stale_sync_date"] = sync_parsed.notna() & dt_parsed.notna() & (sync_parsed < dt_parsed)
        return pd.DataFrame(payload_out)

    target = out_dir / "cea_daily_power_outages.parquet"
    rows, sources = _stream_transform_to_parquet(
        config=config,
        records=records,
        out_path=target,
        transform_batch=_transform_outage,
        schema=outage_schema,
    )
    _record_lineage(lineage, config, target, sources, rows, len(outage_schema), "Streaming CEA daily generating-unit outage log")


def _parse_open_meteo_preamble(raw_path: Path) -> dict[str, Any]:
    """Read latitude, longitude, elevation, timezone from Open-Meteo 2-line CSV preamble."""
    meta: dict[str, Any] = {"latitude": None, "longitude": None, "elevation_m": None, "source_tz": "GMT"}
    if not raw_path.exists():
        return meta
    try:
        with raw_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            reader = csv.reader(fh)
            hdr = next(reader, [])
            vals = next(reader, [])
            if hdr and vals and hdr[0].strip().lower() == "latitude":
                row = dict(zip([h.strip().lower() for h in hdr], vals))
                meta["latitude"] = float(row["latitude"]) if row.get("latitude") else None
                meta["longitude"] = float(row["longitude"]) if row.get("longitude") else None
                meta["elevation_m"] = float(row["elevation"]) if row.get("elevation") else None
                meta["source_tz"] = str(row.get("timezone") or "GMT").strip()
    except (OSError, ValueError):
        pass
    return meta


def _infer_city_name(file_name: str) -> str:
    low = file_name.lower()
    if "delhi" in low:
        return "Delhi"
    if "kolkata" in low:
        return "Kolkata"
    if "chennai" in low:
        return "Chennai"
    if "mumb" in low:
        return "Mumbai"
    if "hyd" in low:
        return "Hyderabad"
    return Path(file_name).stem


def _build_weather_external_silver(
    config: PipelineConfig,
    records: list[dict[str, object]],
    lineage: list[dict[str, Any]],
) -> None:
    if not records:
        return
    out_dir = config.silver_dir / "india" / "weather_external"
    era5_frames: list[pd.DataFrame] = []
    era5_sources: list[str] = []
    fc_frames: list[pd.DataFrame] = []
    fc_sources: list[str] = []

    col_rename = {
        "time": "timestamp",
        "temperature_2m (°C)": "temperature_2m_c",
        "relative_humidity_2m (%)": "relative_humidity_2m_pct",
        "dew_point_2m (°C)": "dew_point_2m_c",
        "precipitation (mm)": "precipitation_mm",
        "pressure_msl (hPa)": "pressure_msl_hpa",
        "wind_speed_10m (km/h)": "wind_speed_10m_kmh",
        "wind_direction_10m (°)": "wind_direction_10m_deg",
        "wind_speed_100m (km/h)": "wind_speed_100m_kmh",
        "wind_direction_100m (°)": "wind_direction_100m_deg",
        "shortwave_radiation (W/m²)": "shortwave_radiation_wm2",
        "cloud_cover (%)": "cloud_cover_pct",
    }

    is_v5_1 = is_version_at_least(config.dataset_version, 5, 1)
    for rec in sorted(records, key=lambda r: str(r["relative_path"])):
        p = _cleaned_path(config, rec)
        if not p.exists():
            continue
        rel = str(rec["relative_path"])
        raw_abs = config.project_root / rel
        meta = _parse_open_meteo_preamble(raw_abs)
        df = pq.read_table(p).to_pandas()
        df = df.rename(columns={k: v for k, v in col_rename.items() if k in df.columns})
        ts_parsed = pd.to_datetime(df["timestamp"], errors="coerce")
        df["timestamp"] = ts_parsed
        num_cols = [v for k, v in col_rename.items() if v != "timestamp" and v in df.columns]
        df = _cast_floats(df, num_cols)
        if "wind_speed_10m_kmh" in df.columns:
            df["wind_speed_10m_ms"] = df["wind_speed_10m_kmh"] / 3.6
        if "wind_speed_100m_kmh" in df.columns:
            df["wind_speed_100m_ms"] = df["wind_speed_100m_kmh"] / 3.6
        df["city"] = _infer_city_name(str(rec["file_name"]))
        df["latitude"] = meta["latitude"]
        df["longitude"] = meta["longitude"]
        df["elevation_m"] = meta["elevation_m"]
        df["source_tz"] = meta["source_tz"]
        df["source_file"] = str(rec["file_name"])
        df["dataset_version"] = config.dataset_version
        is_fc = "forecast_archive" in rel.lower()
        if is_v5_1:
            df["timestamp_utc"] = ts_parsed
            df["timestamp_ist"] = ts_parsed + pd.Timedelta(hours=5, minutes=30)
            df["weather_source"] = "open_meteo_forecast_archive" if is_fc else "open_meteo_era5"
            df["weather_type"] = "forecast_archive" if is_fc else "reanalysis"
            df["forecast_horizon_verified"] = False

        if is_fc:
            fc_frames.append(df)
            fc_sources.append(rel)
        else:
            era5_frames.append(df)
            era5_sources.append(rel)

    if era5_frames:
        era5_df = pd.concat(era5_frames, ignore_index=True)
        target = out_dir / "open_meteo_era5_hourly.parquet"
        rows = _write_parquet(era5_df, target)
        _record_lineage(lineage, config, target, era5_sources, rows, len(era5_df.columns), "Open-Meteo ERA5 hourly city weather (Delhi, Kolkata, Chennai, Mumbai)")

    if fc_frames:
        fc_df = pd.concat(fc_frames, ignore_index=True)
        target = out_dir / "open_meteo_forecast_archive_hourly.parquet"
        rows = _write_parquet(fc_df, target)
        _record_lineage(lineage, config, target, fc_sources, rows, len(fc_df.columns), "Open-Meteo forecast archive hourly city weather (5 Indian cities)")


def build_v5_extension_silvers(
    config: PipelineConfig,
    ctx: StandardizationContext,
    by_family: dict[str, list[dict[str, object]]],
    lineage: list[dict[str, Any]],
) -> None:
    """Build domain Silver tables for all v5 external and grid-monitoring dataset families."""
    _build_battery_external_silver(config, by_family.get("battery_external", []), lineage)
    _build_diesel_equipment_external_silver(config, by_family.get("diesel_equipment_external", []), lineage)
    _build_wind_equipment_external_silver(config, by_family.get("wind_equipment_external", []), lineage)
    _build_generation_external_silver(config, ctx, by_family.get("generation_external", []), lineage)
    _build_distribution_network_silver(config, by_family.get("distribution_network", []), lineage)
    _build_grid_sentinel_silver(config, ctx, by_family.get("grid_sentinel", []), lineage)
    _build_smart_meter_silver(config, by_family.get("smart_meter", []), lineage)
    _build_substation_load_silver(config, by_family.get("substation_load", []), lineage)
    _build_grid_outage_silver(config, ctx, by_family.get("grid_outage", []), lineage)
    _build_weather_external_silver(config, by_family.get("weather_external", []), lineage)
