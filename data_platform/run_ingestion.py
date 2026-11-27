"""CLI entrypoint for Milestone 2 Bronze ingestion."""

from __future__ import annotations

import argparse
from pathlib import Path

from data_platform.ingestion.runner import run_milestone2


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridGuard Milestone 2 Bronze ingestion.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root path.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    parser.add_argument("--force", action="store_true", help="Re-ingest even if hash already ingested.")
    parser.add_argument("--limit", type=int, default=None, help="Ingest only the first N files.")
    parser.add_argument("--family", type=str, default=None, help="Filter by dataset_family.")
    args = parser.parse_args()

    summary = run_milestone2(
        project_root=args.project_root,
        config_path=args.config,
        force=args.force,
        limit=args.limit,
        dataset_family=args.family,
    )
    print(
        f"Milestone 2 completed: run_id={summary['run_id']}, "
        f"processed={summary['files_processed']}, "
        f"skipped={summary['files_skipped']}, "
        f"failed={summary['files_failed']}, "
        f"rows={summary['total_rows_ingested']}"
    )


if __name__ == "__main__":
    main()
