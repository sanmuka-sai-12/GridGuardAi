"""CLI entrypoint for Milestone 6 & 7 standardization and Silver Parquet generation."""

from __future__ import annotations

import argparse
from pathlib import Path

from data_platform.transformations.silver_builder import run_milestone6_7


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridGuard Milestone 6 & 7 Silver generation.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root path.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    args = parser.parse_args()

    summary = run_milestone6_7(project_root=args.project_root, config_path=args.config)
    print(
        f"Milestone 6 & 7 completed: silver_outputs={summary['silver_outputs_count']}, "
        f"total_rows={summary['total_silver_rows']}"
    )


if __name__ == "__main__":
    main()
