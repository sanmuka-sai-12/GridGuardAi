"""Transformation & code-checksum registry across all pipeline stages."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_STAGE_MODULES: tuple[tuple[str, str, str], ...] = (
    ("ingestion", "data_platform/ingestion/runner.py", "Bronze parquet conversion, encoding/MIME checks, raw immutability"),
    ("cleaning", "data_platform/cleaning/engine.py", "Type parsing, unit extraction, quarantine routing, deduplication"),
    ("silver", "data_platform/transformations/silver_builder.py", "Silver canonical schemas, UTC/IST normalization, standard units"),
    ("gold", "data_platform/transformations/gold_builder.py", "Domain-integrated analytical Gold tables across 8 energy domains"),
    ("feature_engineering", "data_platform/feature_engineering/feature_builder.py", "Strictly causal lag, rolling, calendar, and cyclical features"),
    ("model_ready", "data_platform/model_preparation/model_prep.py", "Chronological train/val/test and cell-grouped splits for 8 tasks"),
)


def _sha256_file(path: Path) -> str:
    if not path.exists():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_transformation_registry(
    project_root: Path,
    config_version: str = "v5.1",
) -> dict[str, Any]:
    """Compute immutable SHA-256 code & config hashes for every pipeline transformation stage."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    candidates = [
        project_root / f"config_{config_version.replace('.', '_')}" / "pipeline.yaml",
        project_root / "config_v5_1" / "pipeline.yaml",
        project_root / "config" / "pipeline.yaml",
    ]
    cfg_yaml = next((p for p in candidates if p.exists()), project_root / "config" / "pipeline.yaml")
    cfg_hash = _sha256_file(cfg_yaml)

    entries: list[dict[str, Any]] = []
    for stage, rel_script, summary in _STAGE_MODULES:
        script_path = project_root / rel_script
        code_hash = _sha256_file(script_path)
        t_id = hashlib.sha256(f"{stage}|{rel_script}|{config_version}".encode("utf-8")).hexdigest()[:32]
        entries.append(
            {
                "transform_id": t_id,
                "stage": stage,
                "target_table": f"stage:{stage}",
                "source_tables_json": [],
                "script_path": rel_script,
                "code_sha256": code_hash,
                "config_version": config_version,
                "rules_summary": summary,
                "recorded_at": now_iso,
            }
        )

    return {
        "generated_at": now_iso,
        "config_version": config_version,
        "config_sha256": cfg_hash,
        "transformations_count": len(entries),
        "transformations": entries,
    }
