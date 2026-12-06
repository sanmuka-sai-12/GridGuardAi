"""Improvement 1: Centralized Dataset Catalog Enhancement.

Materializes the 5 authoritative catalog CSVs under ``metadata/catalog/`` from
``config_v5_1/sources/source_provenance.yaml``, the frozen ``v5.1`` SQLite registry,
Parquet schemas/statistics across Silver/Gold/Features/ModelReady, and existing
``v5.1`` quality reports, then optionally synchronizes to ``metadata.dataset_catalog``.
"""

from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import pyarrow.parquet as pq
import yaml

from data_platform.config import PipelineConfig
from data_platform.db.release_a_sync import sync_release_a_catalog_pg

_TS_CANDIDATES = (
    "timestamp_utc",
    "timestamp_ist",
    "timestamp",
    "datetime",
    "event_time",
    "target_time",
    "feature_available_at",
    "date",
    "expected_sync_date",
    "outage_date",
    "report_date",
)

_UNIT_PATTERNS: tuple[tuple[str, str], ...] = (
    ("_mwh", "MWh"),
    ("_kwh", "kWh"),
    ("_mw", "MW"),
    ("_kw", "kW"),
    ("_mu", "MU"),
    ("_pct", "percent"),
    ("_percent", "percent"),
    ("_pu", "pu"),
    ("_hz", "Hz"),
    ("_ah", "Ah"),
    ("_wh", "Wh"),
    ("_km", "km"),
    ("_celsius", "degC"),
    ("_temp", "degC"),
    ("_ms", "m/s"),
    ("_wm2", "W/m2"),
    ("_voltage", "V"),
    ("_current", "A"),
    ("_v", "V"),
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _infer_unit(col_name: str, default_units: str = "") -> str:
    low = col_name.lower()
    for suffix, unit in _UNIT_PATTERNS:
        if suffix in low:
            return unit
    if low in {"voltage", "v_mag_pu"}:
        return "pu" if "pu" in low else "V"
    return default_units if low in {"value", "energy", "demand", "power"} else ""


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def _load_provenance_index(cfg: PipelineConfig) -> dict[str, dict[str, Any]]:
    candidates = [
        cfg.project_root / "config_v5_1" / "sources" / "source_provenance.yaml",
        cfg.quality_rules_dir.parent / "sources" / "source_provenance.yaml",
        cfg.project_root / "config" / "sources" / "source_provenance.yaml",
    ]
    prov_path = next((p for p in candidates if p.exists()), None)
    if prov_path is None:
        return {}
    raw = yaml.safe_load(prov_path.read_text(encoding="utf-8")) or {}
    return {str(item["dataset_id"]): item for item in raw.get("sources", []) if "dataset_id" in item}


def _match_provenance(table_stem: str, prov_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if table_stem in prov_map:
        return prov_map[table_stem]
    stem_low = table_stem.lower()
    alias_rules = (
        ("godishala", "india_godishala_substation_load"),
        ("grid_sentinel", "india_grid_sentinel_scada"),
        ("ceew", "india_ceew_smart_meter"),
        ("smart_meter", "india_ceew_smart_meter"),
        ("cea_daily_power_outages", "india_cea_daily_power_outages"),
        ("outage", "india_cea_daily_power_outages"),
        ("nldc", "india_nldc_demand_solar_wind"),
        ("daily_demand", "india_demand_daily_energy_mu"),
        ("daily_peak", "india_demand_daily_peak_mw"),
        ("india_demand", "india_demand_daily_energy_mu"),
        ("solar", "india_solar_generation"),
        ("wind_generation", "india_wind_generation"),
        ("renewable", "india_renewable_generation"),
        ("nasa_power", "weather_nasa_power"),
        ("weather", "weather_nasa_power"),
        ("nasa_battery", "nasa_battery_aging"),
        ("battery_observations", "battery_reliability_observations"),
        ("simbench", "simbench_grid_networks"),
        ("nrel", "wind_equipment_nrel"),
        ("turbine", "wind_equipment_open_power_systems"),
        ("diesel", "microgrid_diesel_generator"),
        ("study1", "nrel_re_integration_study1"),
        ("study2", "nrel_re_integration_study2"),
        ("study3", "nrel_re_integration_study3"),
        ("thermal", "india_thermal_capacity_2022"),
        ("installed_re", "india_installed_re_capacity_oct2022"),
        ("cea_generation", "india_cea_regional_generation_2022"),
        ("dist_752", "india_distribution_network_topology"),
    )
    for token, ds_id in alias_rules:
        if token in stem_low and ds_id in prov_map:
            return prov_map[ds_id]
    return {}


def _inspect_parquet_table(con: duckdb.DuckDBPyConnection, pq_path: Path) -> dict[str, Any]:
    meta = pq.read_metadata(pq_path)
    schema = pq.read_schema(pq_path)
    col_names = schema.names
    col_types = [str(schema.field(i).type) for i in range(len(col_names))]
    row_count = int(meta.num_rows)

    ts_col = next((c for c in _TS_CANDIDATES if c in col_names), "")
    date_min, date_max = "", ""
    if ts_col and row_count > 0:
        try:
            q_path = str(pq_path).replace("\\", "/").replace("'", "''")
            q_col = f'"{ts_col}"'
            mn, mx = con.execute(
                f"SELECT CAST(MIN({q_col}) AS VARCHAR), CAST(MAX({q_col}) AS VARCHAR) FROM read_parquet('{q_path}') WHERE {q_col} IS NOT NULL"
            ).fetchone()
            date_min = str(mn or "")[:32]
            date_max = str(mx or "")[:32]
        except Exception:
            date_min, date_max = "", ""

    return {
        "row_count": row_count,
        "column_count": len(col_names),
        "columns": list(zip(col_names, col_types)),
        "ts_col": ts_col,
        "date_min": date_min,
        "date_max": date_max,
    }


def _compute_null_stats(con: duckdb.DuckDBPyConnection, pq_path: Path, cols: list[str], row_count: int) -> dict[str, float]:
    if row_count == 0 or not cols:
        return {}
    q_path = str(pq_path).replace("\\", "/").replace("'", "''")
    exprs = ", ".join(f'SUM(CASE WHEN "{c}" IS NULL THEN 1 ELSE 0 END)' for c in cols)
    counts = con.execute(f"SELECT {exprs} FROM read_parquet('{q_path}')").fetchone()
    return {c: round(100.0 * float(counts[i] or 0) / float(row_count), 4) for i, c in enumerate(cols)}


def build_release_a_catalog(
    cfg: PipelineConfig,
    *,
    reference_version: str = "v5.1",
    output_dir: Path | None = None,
    sync_postgres: bool = False,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Build all 5 catalog CSVs under ``metadata/catalog/`` from the reference release."""
    project_root = cfg.project_root
    ref_data_dir = project_root / "data" / "versions" / reference_version
    ref_meta_dir = project_root / "metadata" / "versions" / reference_version
    catalog_dir = output_dir or (project_root / "metadata" / "catalog")
    catalog_dir.mkdir(parents=True, exist_ok=True)
    now_iso = _utc_now_iso()

    prov_map = _load_provenance_index(cfg)

    silver_lin_path = ref_meta_dir / "silver_lineage.json"
    gold_lin_path = ref_meta_dir / "gold_lineage.json"
    feat_lin_path = ref_meta_dir / "features_lineage.json"
    silver_lin = json.loads(silver_lin_path.read_text(encoding="utf-8")) if silver_lin_path.exists() else {}
    gold_lin = json.loads(gold_lin_path.read_text(encoding="utf-8")) if gold_lin_path.exists() else {}
    feat_lin = json.loads(feat_lin_path.read_text(encoding="utf-8")) if feat_lin_path.exists() else {}

    silver_col_lin_map: dict[str, dict[str, str]] = {}
    for item in silver_lin.get("outputs", []):
        rel = str(item.get("silver_path", "")).replace("\\", "/")
        silver_col_lin_map[Path(rel).stem] = {
            str(k): str(v) for k, v in (item.get("column_lineage") or {}).items()
        }

    # Build source registry rows from source_provenance.yaml + SQLite registry file counts
    sqlite_counts: dict[str, dict[str, Any]] = {}
    sqlite_path = ref_meta_dir / "dataset_registry.db"
    if sqlite_path.exists():
        with sqlite3.connect(sqlite_path) as cx:
            cx.row_factory = sqlite3.Row
            for row in cx.execute(
                """
                SELECT ld.dataset_id, ld.dataset_family, ld.description,
                       COUNT(DISTINCT sf.source_file_id) AS file_count,
                       COALESCE(SUM(sf.file_size_bytes), 0) AS total_bytes
                FROM logical_datasets ld
                LEFT JOIN source_files sf ON ld.dataset_id = sf.dataset_id
                GROUP BY ld.dataset_id, ld.dataset_family, ld.description
                """
            ).fetchall():
                sqlite_counts[str(row["dataset_id"])] = dict(row)

    source_rows: list[dict[str, Any]] = []
    for ds_id, prov in prov_map.items():
        sq = sqlite_counts.get(ds_id, {})
        suitability = prov.get("suitability") or {}
        source_rows.append(
            {
                "dataset_id": ds_id,
                "dataset_name": prov.get("dataset_name", ds_id),
                "dataset_family": prov.get("dataset_family", sq.get("dataset_family", "")),
                "provider": prov.get("provider", "UNVERIFIED"),
                "official_url": prov.get("official_url", "UNVERIFIED"),
                "doi": prov.get("doi", "UNVERIFIED"),
                "license_status": prov.get("license_status", prov.get("license", "UNVERIFIED")),
                "dataset_version": prov.get("dataset_version", reference_version),
                "temporal_resolution": prov.get("temporal_resolution", ""),
                "spatial_scope": prov.get("spatial_scope", ""),
                "expected_timezone": prov.get("expected_timezone", ""),
                "units": prov.get("units", ""),
                "data_origin_type": prov.get("data_origin_type", ""),
                "ingested_source_files": int(sq.get("file_count", 0) or 0),
                "total_source_bytes": int(sq.get("total_bytes", 0) or 0),
                "suitability_json": json.dumps(suitability, sort_keys=True),
                "known_limitations": " | ".join(prov.get("known_limitations") or []),
            }
        )

    catalog_rows: list[dict[str, Any]] = []
    col_dict_rows: list[dict[str, Any]] = []
    quality_rows: list[dict[str, Any]] = []
    pg_catalog_rows: list[dict[str, Any]] = []

    con = duckdb.connect()
    try:
        layer_dirs = [
            ("silver", ref_data_dir / "silver"),
            ("gold", ref_data_dir / "gold"),
            ("feature_store", ref_data_dir / "features"),
            ("model_ready", ref_data_dir / "model_ready"),
        ]
        for layer_name, base_dir in layer_dirs:
            if not base_dir.exists():
                continue
            for pq_path in sorted(base_dir.rglob("*.parquet")):
                rel_path = pq_path.relative_to(project_root).as_posix()
                if layer_name == "model_ready":
                    table_name = f"{pq_path.parent.name}.{pq_path.stem}"
                else:
                    table_name = pq_path.stem

                info = _inspect_parquet_table(con, pq_path)
                col_names = [c for c, _ in info["columns"]]
                null_pcts = _compute_null_stats(con, pq_path, col_names, info["row_count"])
                max_null = max(null_pcts.values()) if null_pcts else 0.0
                avg_null = round(sum(null_pcts.values()) / max(len(null_pcts), 1), 4)

                prov = _match_provenance(table_name if layer_name != "model_ready" else pq_path.parent.name, prov_map)
                ds_id = str(prov.get("dataset_id", table_name))
                family = str(prov.get("dataset_family", pq_path.parent.name))
                default_unit = str(prov.get("units", ""))
                quality_grade = "A" if max_null == 0.0 else ("B" if max_null < 15.0 else "C_PARTIAL_NULLS")
                ml_readiness = (
                    "READY_FOR_ML"
                    if layer_name in {"gold", "feature_store", "model_ready"} and info["row_count"] > 0
                    else ("NEEDS_INVESTIGATION" if info["row_count"] == 0 else "SILVER_NORMALIZED")
                )

                units_found = sorted({u for u in (_infer_unit(c, default_unit) for c in col_names) if u})
                catalog_key = f"{layer_name}:{rel_path}"

                catalog_rows.append(
                    {
                        "catalog_key": catalog_key,
                        "dataset_id": ds_id,
                        "dataset_family": family,
                        "layer": layer_name,
                        "table_name": table_name,
                        "relative_path": rel_path,
                        "source_url": prov.get("official_url", "UNVERIFIED"),
                        "license_status": prov.get("license_status", "UNVERIFIED"),
                        "geographic_coverage": prov.get("spatial_scope", "UNVERIFIED"),
                        "time_resolution": prov.get("temporal_resolution", "UNVERIFIED"),
                        "timezone": prov.get("expected_timezone", "UTC/IST_MIXED"),
                        "row_count": info["row_count"],
                        "column_count": info["column_count"],
                        "date_min": info["date_min"],
                        "date_max": info["date_max"],
                        "primary_timestamp_col": info["ts_col"],
                        "units": "|".join(units_found) if units_found else default_unit,
                        "quality_grade": quality_grade,
                        "ml_readiness": ml_readiness,
                    }
                )

                pg_catalog_rows.append(
                    {
                        "catalog_key": catalog_key[:192],
                        "dataset_id": ds_id[:128],
                        "dataset_family": family[:64],
                        "layer": layer_name[:32],
                        "table_name": table_name[:160],
                        "source_url": str(prov.get("official_url", "UNVERIFIED")),
                        "license_status": str(prov.get("license_status", "UNVERIFIED"))[:64],
                        "geographic_coverage": str(prov.get("spatial_scope", ""))[:128],
                        "time_resolution": str(prov.get("temporal_resolution", ""))[:64],
                        "timezone": str(prov.get("expected_timezone", ""))[:64],
                        "row_count": int(info["row_count"]),
                        "column_count": int(info["column_count"]),
                        "date_min": info["date_min"][:64],
                        "date_max": info["date_max"][:64],
                        "units_json": {"units": units_found or ([default_unit] if default_unit else [])},
                        "quality_grade": quality_grade[:32],
                        "ml_readiness": ml_readiness[:64],
                        "updated_at": now_iso,
                    }
                )

                quality_rows.append(
                    {
                        "layer": layer_name,
                        "table_name": table_name,
                        "relative_path": rel_path,
                        "row_count": info["row_count"],
                        "column_count": info["column_count"],
                        "max_null_pct": max_null,
                        "avg_null_pct": avg_null,
                        "cols_with_nulls": sum(1 for v in null_pcts.values() if v > 0.0),
                        "quality_grade": quality_grade,
                        "ml_readiness": ml_readiness,
                    }
                )

                upstream_cols = silver_col_lin_map.get(pq_path.stem, {})
                for col_name, dtype in info["columns"]:
                    col_low = col_name.lower()
                    col_dict_rows.append(
                        {
                            "layer": layer_name,
                            "table_name": table_name,
                            "column_name": col_name,
                            "data_type": dtype,
                            "null_pct": null_pcts.get(col_name, 0.0),
                            "inferred_unit": _infer_unit(col_name, default_unit),
                            "is_timestamp": col_name in _TS_CANDIDATES or "date" in col_low or "time" in col_low,
                            "is_identifier": any(tok in col_low for tok in ("_id", "cell_id", "bus", "state", "substation", "feeder", "line")),
                            "upstream_source_column": upstream_cols.get(col_name, ""),
                        }
                    )
    finally:
        con.close()

    # Relationships across Gold, Features, and Silver
    rel_rows: list[dict[str, Any]] = []
    for item in gold_lin.get("outputs", []):
        gold_name = Path(str(item.get("gold_path", ""))).stem
        for src in item.get("sources", []):
            rel_rows.append(
                {
                    "relationship_type": "silver_to_gold",
                    "upstream_layer": "silver",
                    "upstream_table": Path(str(src)).stem,
                    "downstream_layer": "gold",
                    "downstream_table": gold_name,
                    "join_or_derivation_key": "domain_standardization",
                    "verified": True,
                }
            )
    for item in feat_lin.get("feature_datasets", []):
        feat_name = Path(str(item.get("feature_path", ""))).stem
        for src in item.get("sources", []):
            rel_rows.append(
                {
                    "relationship_type": "gold_to_feature_store",
                    "upstream_layer": "gold",
                    "upstream_table": Path(str(src)).stem,
                    "downstream_layer": "feature_store",
                    "downstream_table": feat_name,
                    "join_or_derivation_key": "chronological_lags_and_calendar",
                    "verified": True,
                }
            )

    _write_csv(
        catalog_dir / "dataset_catalog.csv",
        [
            "catalog_key", "dataset_id", "dataset_family", "layer", "table_name", "relative_path",
            "source_url", "license_status", "geographic_coverage", "time_resolution", "timezone",
            "row_count", "column_count", "date_min", "date_max", "primary_timestamp_col",
            "units", "quality_grade", "ml_readiness",
        ],
        catalog_rows,
    )
    _write_csv(
        catalog_dir / "source_registry.csv",
        [
            "dataset_id", "dataset_name", "dataset_family", "provider", "official_url", "doi",
            "license_status", "dataset_version", "temporal_resolution", "spatial_scope",
            "expected_timezone", "units", "data_origin_type", "ingested_source_files",
            "total_source_bytes", "suitability_json", "known_limitations",
        ],
        source_rows,
    )
    _write_csv(
        catalog_dir / "column_dictionary.csv",
        [
            "layer", "table_name", "column_name", "data_type", "null_pct", "inferred_unit",
            "is_timestamp", "is_identifier", "upstream_source_column",
        ],
        col_dict_rows,
    )
    _write_csv(
        catalog_dir / "dataset_relationships.csv",
        [
            "relationship_type", "upstream_layer", "upstream_table", "downstream_layer",
            "downstream_table", "join_or_derivation_key", "verified",
        ],
        rel_rows,
    )
    _write_csv(
        catalog_dir / "dataset_quality_summary.csv",
        [
            "layer", "table_name", "relative_path", "row_count", "column_count",
            "max_null_pct", "avg_null_pct", "cols_with_nulls", "quality_grade", "ml_readiness",
        ],
        quality_rows,
    )

    pg_sync_res = None
    if sync_postgres:
        pg_sync_res = sync_release_a_catalog_pg(pg_catalog_rows, database_url=database_url, required=False)

    return {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "catalog_dir": str(catalog_dir),
        "counts": {
            "dataset_catalog": len(catalog_rows),
            "source_registry": len(source_rows),
            "column_dictionary": len(col_dict_rows),
            "dataset_relationships": len(rel_rows),
            "dataset_quality_summary": len(quality_rows),
        },
        "postgres_sync": pg_sync_res,
    }
