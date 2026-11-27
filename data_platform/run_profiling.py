"""CLI entrypoint for Milestone 3 schema discovery & DuckDB profiling."""

from __future__ import annotations

import argparse
from pathlib import Path

from data_platform.profiling.profiler import run_milestone3


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridGuard Milestone 3 profiling and schema discovery.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root path.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    parser.add_argument("--family", type=str, default=None, help="Filter by dataset_family.")
    args = parser.parse_args()

    summary = run_milestone3(
        project_root=args.project_root,
        config_path=args.config,
        dataset_family=args.family,
    )
    print(
        f"Milestone 3 completed: run_id={summary['run_id']}, "
        f"tables={summary['tables_profiled']}, "
        f"rows={summary['total_rows_profiled']}, "
        f"dups={summary['total_duplicate_rows']}, "
        f"nulls={summary['total_null_cells']}"
    )


if __name__ == "__main__":
    main()
