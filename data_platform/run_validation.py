"""CLI entrypoint for Milestone 4 Pandera data contract validation."""

from __future__ import annotations

import argparse
from pathlib import Path

from data_platform.validation.validator import run_milestone4


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridGuard Milestone 4 Pandera validation.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root path.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    parser.add_argument("--family", type=str, default=None, help="Filter by dataset_family.")
    args = parser.parse_args()

    summary = run_milestone4(
        project_root=args.project_root,
        config_path=args.config,
        dataset_family=args.family,
    )
    print(
        f"Milestone 4 completed: validated={summary['tables_validated']}, "
        f"passed={summary['tables_passed']}, "
        f"failed={summary['tables_failed']}, "
        f"simbench_ref_failed={summary['simbench_referential_failures']}"
    )


if __name__ == "__main__":
    main()
