"""CLI entrypoint for Milestone 1: folder preparation, source discovery, and registry."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from data_platform.config import ensure_platform_directories, load_pipeline_config
from data_platform.db.postgres_sync import register_pipeline_run_pg, resolve_pg_sync_mode, sync_sqlite_registry_to_postgres
from data_platform.discovery.scanner import discover_sources, write_discovery_outputs
from data_platform.logging_utils import get_logger
from data_platform.registry.sqlite_registry import SQLiteDatasetRegistry


def run_milestone1(
    project_root: Path | None = None,
    config_path: Path | None = None,
    sync_postgres: bool | None = None,
    dataset_version: str = "v1",
) -> dict[str, object]:
    """Execute Milestone 1 directory setup, source discovery, manifest generation, and registration."""
    config = load_pipeline_config(project_root=project_root, config_path=config_path, dataset_version=dataset_version)
    created_dirs = ensure_platform_directories(config)
    logger = get_logger("gridguard.milestone1", log_file=config.discovery_log)

    started_at = datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    logger.info("milestone1_started project_root=%s created_dirs=%d", config.project_root, len(created_dirs))

    records, report = discover_sources(config, logger=logger)
    report["dataset_version"] = config.dataset_version
    write_discovery_outputs(config, records, report)

    completed_at = datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    registry = SQLiteDatasetRegistry(config.registry_db)
    run_id = registry.register_discovery_results(
        records=records,
        report=report,
        rules=config.classification_rules,
        started_at=started_at,
        completed_at=completed_at,
        logger=logger,
    )

    should_sync, pg_required = resolve_pg_sync_mode(sync_postgres, project_root)
    pg_run_id = None
    if should_sync:
        sync_sqlite_registry_to_postgres(config.registry_db, logger=logger, required=pg_required)
        pg_run_id = register_pipeline_run_pg(
            stage_name="milestone1_discovery",
            started_at=started_at,
            completed_at=completed_at,
            status="success",
            summary={
                "total_files": len(records),
                "unique_checksums": report.get("unique_checksums", 0),
                "duplicate_groups": report.get("duplicate_content_groups_count", 0),
                "unclassified_count": report.get("unclassified_count", 0),
            },
            required=pg_required,
        )

    logger.info("milestone1_finished run_id=%d pg_run_id=%s total_files=%d", run_id, pg_run_id, len(records))
    return {
        "run_id": run_id,
        "pg_run_id": pg_run_id,
        "created_dirs_count": len(created_dirs),
        "total_files": len(records),
        "registry_source_files": registry.count_source_files(),
        "registry_logical_datasets": registry.count_logical_datasets(),
        "report": report,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridGuard Milestone 1 source discovery.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root path.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    args = parser.parse_args()
    result = run_milestone1(project_root=args.project_root, config_path=args.config)
    print(
        f"Milestone 1 completed: run_id={result['run_id']}, "
        f"files={result['total_files']}, "
        f"logical_datasets={result['registry_logical_datasets']}"
    )


if __name__ == "__main__":
    main()
