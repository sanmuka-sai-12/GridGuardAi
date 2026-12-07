"""Model registry builder and query utilities with SHA-256 checksums (M10)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ml.common.config_loader import ensure_ml_artifact_dirs, load_all_task_contracts, load_ml_config
from ml.common.exceptions import ModelNotFoundError
from ml.common.reproducibility import collect_runtime_provenance, sha256_file, utc_now_iso
from ml.common.schemas import MLConfig
from ml.data_access.modelready_reader import load_task_splits
from ml.features import build_task_features
from ml.registry.artifact_metadata import ModelMetadata
from ml.training.train_baseline import REGRESSION_TASK_BOUNDS


def build_model_registry(cfg: MLConfig | None = None) -> dict[str, Any]:
    """Assemble and persist ``artifacts/ml/metadata/model_registry.json`` from M5/M6/M7."""
    cfg = cfg or load_ml_config()
    ensure_ml_artifact_dirs(cfg)
    contracts = load_all_task_contracts(cfg)

    m5 = json.loads((cfg.reports_dir / "m5_advanced_summary.json").read_text(encoding="utf-8"))
    m6_path = cfg.metrics_dir / "anomaly" / "anomaly_summary.json"
    m6 = json.loads(m6_path.read_text(encoding="utf-8")) if m6_path.exists() else None
    m7_path = cfg.metrics_dir / "uncertainty" / "uncertainty_summary.json"
    m7 = json.loads(m7_path.read_text(encoding="utf-8")) if m7_path.exists() else None

    prov = collect_runtime_provenance(cfg.project_root)
    now_iso = utc_now_iso()
    entries: dict[str, dict[str, Any]] = {}

    for tid in REGRESSION_TASK_BOUNDS:
        contract = contracts[tid]
        m5_t = m5["tasks"][tid]
        sel_name = m5_t["selected_model"]
        m5_rec = next(r for r in m5_t["models"] if r["model"] == sel_name)

        art_path = cfg.models_dir / f"{tid}_best.joblib"
        if not art_path.exists():
            raise ModelNotFoundError(f"Expected model artifact missing: {art_path}")

        int_path = cfg.models_dir / f"{tid}_intervals.joblib"
        int_rel = str(int_path.relative_to(cfg.project_root)).replace("\\", "/") if int_path.exists() else None
        int_sha = sha256_file(int_path) if int_path.exists() else None
        int_method = m7["tasks"][tid]["selected_method"] if (m7 and tid in m7.get("tasks", {})) else None

        # Derive exact ordered feature list cleanly from 1-row slice
        _, _, te_raw = load_task_splits(cfg, contract)
        _, fcols, _ = build_task_features(te_raw.iloc[:2], contract, include_engineered=True)

        meta = ModelMetadata(
            task_id=tid,
            task_type=contract.task_type,
            model_name=sel_name,
            model_version="v5.2-ml-1.0",
            dataset_version=cfg.dataset_version,
            target_column=contract.target_column,
            units=contract.units,
            readiness_status=contract.readiness_status,
            feature_columns=fcols,
            base_feature_count=len(contract.approved_features),
            artifact_path=str(art_path.relative_to(cfg.project_root)).replace("\\", "/"),
            artifact_sha256=sha256_file(art_path),
            interval_artifact_path=int_rel,
            interval_sha256=int_sha,
            interval_method=int_method,
            val_metrics=m5_rec["val_metrics"],
            test_metrics=m5_rec["test_metrics"],
            known_limitations=list(contract.known_limitations),
            created_at_utc=now_iso,
            provenance=prov,
        )
        entries[tid] = meta.to_dict()

    # Anomaly detector registration
    anom_tid = "anomaly_battery_microgrid"
    anom_art = cfg.models_dir / f"{anom_tid}_best.joblib"
    if m6 and anom_art.exists():
        anom_c = contracts[anom_tid]
        _, _, anom_te = load_task_splits(cfg, anom_c)
        _, anom_cols, _ = build_task_features(anom_te.iloc[:2], anom_c, include_engineered=True)
        meta_anom = ModelMetadata(
            task_id=anom_tid,
            task_type=anom_c.task_type,
            model_name="two_stage_statistical_plus_isolation_forest",
            model_version="v5.2-ml-1.0",
            dataset_version=cfg.dataset_version,
            target_column=anom_c.target_column,
            units=anom_c.units,
            readiness_status=anom_c.readiness_status,
            feature_columns=anom_cols,
            base_feature_count=len(anom_c.approved_features),
            artifact_path=str(anom_art.relative_to(cfg.project_root)).replace("\\", "/"),
            artifact_sha256=sha256_file(anom_art),
            interval_artifact_path=None,
            interval_sha256=None,
            interval_method=None,
            val_metrics=m6["detectors"]["isolation_forest"]["val"],
            test_metrics=m6["detectors"]["combined_two_stage_test"],
            known_limitations=list(anom_c.known_limitations),
            created_at_utc=now_iso,
            provenance=prov,
        )
        entries[anom_tid] = meta_anom.to_dict()

    # Derived renewable sum virtual entry
    ren_c = contracts["renewable_derived_hourly"]
    m5_ren = m5["tasks"]["renewable_derived_hourly"]
    entries["renewable_derived_hourly"] = {
        "task_id": "renewable_derived_hourly",
        "task_type": ren_c.task_type,
        "model_name": m5_ren["selected_model"],
        "model_version": "v5.2-ml-1.0",
        "dataset_version": cfg.dataset_version,
        "target_column": ren_c.target_column,
        "units": ren_c.units,
        "readiness_status": ren_c.readiness_status,
        "component_tasks": ["solar_generation_hourly", "wind_generation_hourly"],
        "artifact_path": None,
        "artifact_sha256": None,
        "val_metrics": m5_ren["val_metrics"],
        "test_metrics": m5_ren["test_metrics"],
        "known_limitations": list(ren_c.known_limitations),
        "created_at_utc": now_iso,
        "provenance": prov,
    }

    reg_payload = {
        "registry_version": "v5.2-ml-1.0",
        "created_at_utc": now_iso,
        "model_count": len(entries),
        "models": entries,
    }
    reg_path = cfg.metadata_dir / "model_registry.json"
    reg_path.write_text(json.dumps(reg_payload, indent=2), encoding="utf-8")
    return reg_payload


def list_registered_models(cfg: MLConfig | None = None) -> dict[str, dict[str, Any]]:
    """Load the persisted model registry dictionary."""
    cfg = cfg or load_ml_config()
    reg_path = cfg.metadata_dir / "model_registry.json"
    if not reg_path.exists():
        raise ModelNotFoundError(f"Model registry missing at {reg_path}. Run build_model_registry() first.")
    return json.loads(reg_path.read_text(encoding="utf-8"))["models"]


def get_registry_entry(task_id: str, cfg: MLConfig | None = None) -> dict[str, Any]:
    """Retrieve a single task's registered metadata record."""
    models = list_registered_models(cfg)
    if task_id not in models:
        raise ModelNotFoundError(f"Task {task_id!r} not registered in ML model registry.")
    return models[task_id]
