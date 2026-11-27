"""CLI entrypoint for Milestone 5 cleaning engine (Stages 6-9)."""

from __future__ import annotations

import argparse
from pathlib import Path

from data_platform.cleaning.engine import run_milestone5


def main() -> None:
    parser = argparse.ArgumentParser(description="Run GridGuard Milestone 5 cleaning engine.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root path.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    parser.add_argument("--family", type=str, default=None, help="Filter by dataset_family.")
    args = parser.parse_args()

    summary = run_milestone5(
        project_root=args.project_root,
        config_path=args.config,
        dataset_family=args.family,
    )
    print(
        f"Milestone 5 completed: tables={summary['tables_cleaned']}, "
        f"rows_in={summary.get('rows_in', 0)}, "
        f"accepted={summary.get('rows_accepted', 0)}, "
        f"quarantined={summary.get('rows_quarantined', 0)}, "
        f"dups_removed={summary.get('exact_duplicates_removed', 0)}, "
        f"outliers_flagged={summary.get('statistical_outliers_flagged', 0)}"
    )


if __name__ == "__main__":
    main()
