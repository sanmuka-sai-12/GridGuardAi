"""One-command GridGuard data engineering platform CLI runner (Stage 20)."""

from __future__ import annotations

import argparse
from pathlib import Path

from data_platform.orchestration.pipeline_runner import STAGE_NAMES, run_full_pipeline
from data_platform.reporting.observability import run_reporting


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the unified GridGuard Data Engineering Pipeline.")
    parser.add_argument("--all", action="store_true", help="Run all 11 pipeline stages end-to-end.")
    parser.add_argument("--from-stage", type=str, default=None, choices=STAGE_NAMES, help="Start execution from this stage.")
    parser.add_argument("--stages", type=str, default=None, help="Comma-separated list of stages to run.")
    parser.add_argument("--report-only", action="store_true", help="Regenerate master observability and lineage reports only.")
    parser.add_argument("--skip-postgres", action="store_true", help="Skip PostgreSQL synchronization.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    args = parser.parse_args()

    if args.report_only:
        rep = run_reporting(project_root=args.project_root, config_path=args.config)
        print(f"Master report regenerated: production_ready={rep['production_ready']}, counts={rep['summary_counts']}")
        return 0 if rep["production_ready"] else 1

    stage_list = [s.strip() for s in args.stages.split(",") if s.strip()] if args.stages else None
    if not args.all and not args.from_stage and not stage_list:
        parser.error("Specify --all, --from-stage <stage>, --stages <s1,s2>, or --report-only.")

    res = run_full_pipeline(
        project_root=args.project_root,
        config_path=args.config,
        from_stage=args.from_stage,
        stages=stage_list,
        sync_postgres=False if args.skip_postgres else None,
    )
    print(
        f"Pipeline finished: status={res['status']}, production_ready={res['production_ready']}, "
        f"pg_run_id={res['pg_run_id']}, counts={res['summary_counts']}"
    )
    return 0 if res["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
