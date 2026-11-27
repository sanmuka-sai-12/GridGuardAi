"""CLI entrypoint for Milestone 9 Gold data products."""

from __future__ import annotations

import argparse
from pathlib import Path

from data_platform.transformations.gold_builder import run_milestone9


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridGuard Milestone 9 Gold data products.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root path.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    args = parser.parse_args()

    summary = run_milestone9(project_root=args.project_root, config_path=args.config)
    print(
        f"Milestone 9 completed: domains={summary['domains_built']}, "
        f"outputs={summary['gold_outputs_count']}, "
        f"total_rows={summary['total_gold_rows']}"
    )


if __name__ == "__main__":
    main()
