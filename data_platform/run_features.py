"""CLI entry point for Milestone 10 feature engineering and model-ready prep."""

from __future__ import annotations

from data_platform.model_preparation.model_prep import run_milestone10


def main() -> int:
    summary = run_milestone10()
    print(
        f"Milestone 10 completed: feature_datasets={summary['feature_datasets']}, "
        f"model_ready_tasks={summary['model_ready_tasks']}, "
        f"tasks={summary['task_names']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
