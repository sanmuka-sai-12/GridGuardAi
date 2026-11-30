"""Phase 4 read-only integrity, Gold-key, join-coverage, and leakage audit."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

import duckdb

from data_platform.config import PipelineConfig, load_pipeline_config
from data_platform.logging_utils import get_logger
from data_platform.model_preparation.model_prep import TASK_SPECS
from data_platform.standardization.timezone_geo import validate_geographic_join, validate_gold_table_keys

GOLD_KEY_SPECS: tuple[dict[str, Any], ...] = (
    {"rel_to_gold": "demand/india_demand_daily.parquet", "pk": ["date"], "required": ["date", "total_energy_mu"], "grain": "1 row per calendar day (All-India)"},
    {"rel_to_gold": "demand/india_demand_hourly.parquet", "pk": ["timestamp_hour"], "required": ["timestamp_hour", "demand_mw"], "grain": "1 row per hour (All-India)"},
    {"rel_to_gold": "demand/telangana_demand_weather_daily.parquet", "pk": ["date"], "required": ["date", "telangana_energy_mu", "temp_mean_c"], "grain": "1 row per calendar day (Telangana + ERA5)", "min_version": "v2"},
    {"rel_to_gold": "weather/india_weather_hourly.parquet", "pk": ["timestamp"], "required": ["timestamp", "temperature_2m_c"], "grain": "1 row per hour (Hyderabad NASA)"},
    {"rel_to_gold": "weather/india_weather_daily.parquet", "pk": ["date"], "required": ["date", "temp_mean_c"], "grain": "1 row per day (Telangana ERA5)"},
    {"rel_to_gold": "renewable/india_renewable_observations_hourly.parquet", "pk": ["timestamp_hour"], "required": ["timestamp_hour", "solar_mw", "wind_mw"], "grain": "1 row per hour (All-India)"},
    {"rel_to_gold": "renewable/india_renewable_modeled_hourly.parquet", "pk": ["timestamp"], "required": ["timestamp", "pv_100kw_modeled_kw"], "grain": "1 row per hour (modeled Hyderabad)"},
    {"rel_to_gold": "battery/battery_operations.parquet", "pk": ["timestamp"], "required": ["timestamp", "battery_power_kw", "state_of_charge_pct"], "grain": "1 row per minute (reference BESS)"},
    {"rel_to_gold": "battery/battery_daily_summary.parquet", "pk": ["date"], "required": ["date", "observations"], "grain": "1 row per observed day (reference BESS)"},
    {"rel_to_gold": "diesel/diesel_fleet_daily.parquet", "pk": ["date", "plant_name", "unit"], "required": ["date", "plant_name", "actual_gwh"], "grain": "1 row per (date, plant_name, unit)"},
    {"rel_to_gold": "diesel/diesel_generator_parameters.parquet", "pk": ["load_percent"], "required": ["load_percent"], "grain": "1 row per load_percent point"},
    {"rel_to_gold": "grid/simbench_network_summary.parquet", "pk": ["subnet", "voltage_level"], "required": ["subnet", "benchmark_origin"], "grain": "1 row per (subnet, voltage_level)"},
)

SAME_TIMESTAMP_WEATHER_COLS: frozenset[str] = frozenset({
    "temperature_2m_c", "specific_humidity_g_kg", "solar_irradiance_wh_m2", "wind_speed_10m_ms",
    "cooling_degree_c", "heating_degree_c", "pv_cell_temp_c", "pv_temp_derate_factor",
    "pv_clearness_proxy", "wind_speed_sq", "wind_speed_cube",
    "wind_3400kw_modeled_kw", "wind_85kw_modeled_kw", "pv_capacity_factor_modeled", "pv_100kw_modeled_kw",
})


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _esc(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def _check_registry(config: PipelineConfig) -> dict[str, Any]:
    if not config.registry_db.exists():
        return {"status": "unverified", "reason": "Registry DB missing"}
    with sqlite3.connect(config.registry_db) as conn:
        conn.row_factory = sqlite3.Row
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(source_files)").fetchall()}
        has_is_active = "is_active" in cols
        total_sf = int(conn.execute("SELECT COUNT(*) FROM source_files").fetchone()[0])
        active_sf = int(conn.execute("SELECT COUNT(*) FROM source_files WHERE is_active = 1").fetchone()[0]) if has_is_active else total_sf
        ing_paths = [
            str(r[0])
            for r in conn.execute("SELECT DISTINCT bronze_output_path FROM ingestion_records WHERE ingestion_status = 'ingested'").fetchall()
        ]
    missing_bronze = [p for p in ing_paths if not (config.project_root / p).exists()]
    return {
        "status": "passed" if not missing_bronze else "failed",
        "has_is_active_column": has_is_active,
        "total_source_files": total_sf,
        "active_source_files": active_sf,
        "ingested_bronze_paths": len(ing_paths),
        "missing_bronze_outputs": missing_bronze[:20],
    }


def _check_battery_published_gaps(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> dict[str, Any]:
    bat_f = config.features_dir / "battery_features.parquet"
    if not bat_f.exists():
        return {"exists": False, "status": "unverified"}
    row = con.execute(
        f"""
        WITH t AS (
            SELECT
                timestamp,
                soc_lag_1,
                EPOCH(CAST(timestamp AS TIMESTAMP)) - EPOCH(LAG(CAST(timestamp AS TIMESTAMP)) OVER (ORDER BY timestamp)) AS dt_sec
            FROM read_parquet('{_esc(bat_f)}')
        )
        SELECT
            COUNT(*) AS total_rows,
            COUNT(*) FILTER (WHERE dt_sec IS NOT NULL AND dt_sec != 60) AS gap_transitions,
            COUNT(*) FILTER (WHERE dt_sec IS NOT NULL AND dt_sec != 60 AND soc_lag_1 IS NOT NULL) AS leaked_lags_across_gaps
        FROM t
        """
    ).fetchone()
    leaked = int(row[2])
    return {
        "exists": True,
        "total_rows": int(row[0]),
        "gap_transitions": int(row[1]),
        "published_leaked_lags_across_gaps": leaked,
        "code_status": "fixed_in_feature_builder",
        "published_artifact_status": "pending_regeneration" if leaked > 0 else "clean",
    }


def _check_model_ready_leakage(con: duckdb.DuckDBPyConnection, config: PipelineConfig) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for spec in TASK_SPECS:
        tdir = config.model_ready_dir / spec.task_name
        tr_p, va_p, te_p = tdir / "train.parquet", tdir / "val.parquet", tdir / "test.parquet"
        if not (tr_p.exists() and va_p.exists() and te_p.exists()):
            findings.append({"task": spec.task_name, "status": "unverified", "reason": "splits missing"})
            continue

        tr_cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_esc(tr_p)}')").fetchall()]
        tr_range = con.execute(f"SELECT COUNT(*), MIN(\"{spec.timestamp_col}\"), MAX(\"{spec.timestamp_col}\") FROM read_parquet('{_esc(tr_p)}')").fetchone()
        va_range = con.execute(f"SELECT COUNT(*), MIN(\"{spec.timestamp_col}\"), MAX(\"{spec.timestamp_col}\") FROM read_parquet('{_esc(va_p)}')").fetchone()
        te_range = con.execute(f"SELECT COUNT(*), MIN(\"{spec.timestamp_col}\"), MAX(\"{spec.timestamp_col}\") FROM read_parquet('{_esc(te_p)}')").fetchone()

        chrono_ok = (tr_range[2] <= va_range[1]) and (va_range[2] <= te_range[1])
        strict_gap_ok = (tr_range[2] < va_range[1]) and (va_range[2] < te_range[1])
        same_ts_wx = sorted(c for c in tr_cols if c in SAME_TIMESTAMP_WEATHER_COLS) if spec.prediction_horizon != "current_step" else []
        explicit_leak_present = [c for c in spec.leakage_cols if c in tr_cols]

        findings.append({
            "task": spec.task_name,
            "horizon": spec.prediction_horizon,
            "train_rows": int(tr_range[0]),
            "val_rows": int(va_range[0]),
            "test_rows": int(te_range[0]),
            "chronological_order_ok": bool(chrono_ok),
            "strict_boundary_no_tie": bool(strict_gap_ok),
            "explicit_leakage_cols_present": explicit_leak_present,
            "same_timestamp_observed_weather_cols": same_ts_wx,
            "forecast_time_status": "nowcast_or_nwp_assumed" if same_ts_wx else "causal",
        })
    return findings


def _check_alembic_status(config: PipelineConfig) -> dict[str, Any]:
    """Inspect Alembic head vs applied DB revision cleanly without failing offline tests."""
    ini_path = config.project_root / "alembic.ini"
    if not ini_path.exists():
        return {"status": "not_configured", "current_revisions": [], "head_revisions": [], "pending_revisions": []}
    try:
        from alembic.config import Config as AlembicConfig
        from alembic.script import ScriptDirectory
        from sqlalchemy import text
        from data_platform.db.session import get_engine

        alembic_cfg = AlembicConfig(str(ini_path))
        script_loc = alembic_cfg.get_main_option("script_location")
        if script_loc and not Path(script_loc).is_absolute():
            alembic_cfg.set_main_option("script_location", str((config.project_root / script_loc).resolve()))
        script = ScriptDirectory.from_config(alembic_cfg)
        head_revs = list(script.get_heads())

        engine = get_engine(config)
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        current_revs = [str(r[0]) for r in rows]
        pending = [r for r in head_revs if r not in set(current_revs)]
        return {
            "status": "passed" if not pending else "pending_migrations",
            "current_revisions": current_revs,
            "head_revisions": head_revs,
            "pending_revisions": pending,
        }
    except Exception as exc:
        return {"status": "unavailable", "reason": f"{type(exc).__name__}: {exc}", "current_revisions": [], "head_revisions": [], "pending_revisions": []}


def run_integrity_audit(
    project_root: Path | None = None,
    config_path: Path | None = None,
    *,
    dataset_version: str = "v1",
) -> dict[str, Any]:
    """Execute Phase 4 read-only integrity audit across registry, Gold, Features, and Model-Ready."""
    t0 = time.perf_counter()
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    logger = get_logger("gridguard.integrity_audit")
    audit_id = f"int_audit_{datetime.now(tz=timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    generated_at = _utc_now()

    registry_status = _check_registry(config)
    alembic_status = _check_alembic_status(config)

    con = duckdb.connect()
    try:
        gold_keys: list[dict[str, Any]] = []
        for spec in GOLD_KEY_SPECS:
            if spec.get("min_version") == "v2" and config.dataset_version == "v1":
                continue
            gold_path = config.gold_dir / spec["rel_to_gold"]
            rel_path = gold_path.relative_to(config.project_root).as_posix()
            res = validate_gold_table_keys(con, gold_path, spec["pk"], spec["required"])
            gold_keys.append({"path": rel_path, "grain": spec["grain"], "pk": spec["pk"], **res})

        bat_gap_status = _check_battery_published_gaps(con, config)
        leakage_findings = _check_model_ready_leakage(con, config)
    finally:
        con.close()

    geo_check = validate_geographic_join("All_India_National", "Hyderabad_Point_0.5x0.625deg")

    code_fixes_implemented = [
        "ING-001: run_milestone2 re-hashes live source files and discovers new files before skipping.",
        "ING-002: sqlite_registry marks deleted/missing sources inactive (is_active=0) without deleting provenance and excludes them from fetch_ingested_records.",
        "Bronze atomic output publication via temporary files + os.replace and path containment checks.",
        "Battery gap-aware lag/rolling utility (add_gap_aware_lags) with 60s continuity and 1/60h throughput.",
        "Reusable timezone_geo utilities for UTC normalization, backward as-of alignment, geo proxy flagging, and Gold PK validation.",
    ]
    pending_migrations: list[str] = []
    if bat_gap_status.get("exists") and int(bat_gap_status.get("published_leaked_lags_across_gaps", 0)) > 0:
        pending_migrations.append(
            "Regenerate battery_features.parquet and anomaly_detection splits to eliminate published cross-gap lags."
        )
    if any(bool(f.get("same_timestamp_observed_weather_cols")) for f in leakage_findings):
        pending_migrations.append(
            "Clarify/version forecast-time vs nowcast assumption for same-timestamp observed weather in 1h_ahead tasks."
        )
    if alembic_status.get("pending_revisions"):
        pending_migrations.append(
            f"Apply pending Alembic migrations: {', '.join(alembic_status['pending_revisions'])}"
        )

    gold_failed = any(g.get("status") == "failed" for g in gold_keys)
    bat_failed = bat_gap_status.get("status") == "failed" or int(bat_gap_status.get("published_leaked_lags_across_gaps", 0)) > 0
    split_failed = any(
        (not f.get("chronological_order_ok", False))
        or (not f.get("strict_boundary_no_tie", False))
        or bool(f.get("explicit_leakage_cols_present"))
        for f in leakage_findings
    )
    overall_status = (
        "failed"
        if (registry_status.get("status") == "failed" or gold_failed or bat_failed or split_failed)
        else ("passed_with_pending_migrations" if pending_migrations else "passed")
    )
    duration_s = round(time.perf_counter() - t0, 3)

    report: dict[str, Any] = {
        "audit_id": audit_id,
        "generated_at": generated_at,
        "duration_seconds": duration_s,
        "overall_status": overall_status,
        "code_fixes_implemented": code_fixes_implemented,
        "pending_downstream_migrations": pending_migrations,
        "registry_consistency": registry_status,
        "alembic_migration_status": alembic_status,
        "gold_key_validation": gold_keys,
        "battery_published_gap_check": bat_gap_status,
        "model_ready_leakage_audit": leakage_findings,
        "geographic_compatibility": geo_check,
    }

    config.quality_reports_dir.mkdir(parents=True, exist_ok=True)
    (config.quality_reports_dir / "integrity_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# GridGuard Phase 4 Integrity & Leakage Audit",
        "",
        f"- **Audit ID**: `{audit_id}`",
        f"- **Generated (UTC)**: `{generated_at}`",
        f"- **Overall Status**: `{overall_status}` (`{duration_s}s`)",
        "",
        "## Gold Primary Key Validation",
        "| Gold Table | Grain | Status | Rows | Dup PKs | Null PKs |",
        "| :--- | :--- | :--- | ---: | ---: | ---: |",
    ]
    for g in gold_keys:
        md_lines.append(
            f"| `{g['path']}` | {g['grain']} | `{g['status']}` | {g.get('row_count', 0):,} | {g.get('duplicate_pk_count')} | {g.get('null_pk_count')} |"
        )
    md_lines.extend([
        "",
        "## Battery Published Artifact Gap Check",
        f"- Gap transitions (`dt != 60s`): `{bat_gap_status.get('gap_transitions')}`",
        f"- Published leaked lags across gaps: `{bat_gap_status.get('published_leaked_lags_across_gaps')}` (code=`{bat_gap_status.get('code_status')}`, artifact=`{bat_gap_status.get('published_artifact_status')}`)",
        "",
        "## Pending Downstream Migrations",
        *([f"- {m}" for m in pending_migrations] if pending_migrations else ["- None"]),
    ])
    (config.quality_reports_dir / "integrity_audit.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    logger.info("integrity_audit_completed audit_id=%s status=%s duration_s=%.3f", audit_id, overall_status, duration_s)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run GridGuard Phase 4 read-only integrity audit.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    parser.add_argument("--dataset-version", type=str, default="v1", help="Target dataset version (v1 or v2).")
    args = parser.parse_args()
    res = run_integrity_audit(project_root=args.project_root, config_path=args.config, dataset_version=args.dataset_version)
    print(f"Integrity audit completed: audit_id={res['audit_id']}, status={res['overall_status']}, duration_s={res['duration_seconds']}")
    return 1 if res["overall_status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
