"""CLI entrypoint for Milestone 8 reconciliation."""

from __future__ import annotations

import argparse
from pathlib import Path

from data_platform.reconciliation.reconciler import run_milestone8


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridGuard Milestone 8 reconciliation.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root path.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    args = parser.parse_args()

    summary = run_milestone8(project_root=args.project_root, config_path=args.config)
    print(
        f"Milestone 8 completed: checks={summary['total_checks']}, "
        f"passed={summary['passed']}, uncertain={summary['uncertain']}, failed={summary['failed']}"
    )


if __name__ == "__main__":
    main()
