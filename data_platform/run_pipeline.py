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
    parser.add_argument("--require-postgres", action="store_true", help="Fail the pipeline if PostgreSQL synchronization fails or is unavailable.")
    parser.add_argument("--project-root", type=Path, default=None, help="Override project root.")
    parser.add_argument("--config", type=Path, default=None, help="Override pipeline.yaml path.")
    parser.add_argument("--dataset-version", type=str, default="v1", help="Target dataset version (e.g. v1 or v2).")
    args = parser.parse_args()

    if args.skip_postgres and args.require_postgres:
        parser.error("--skip-postgres and --require-postgres cannot be used together.")

    if args.report_only:
        rep = run_reporting(project_root=args.project_root, config_path=args.config, dataset_version=args.dataset_version)
        print(
            f"Master report regenerated: data_pipeline_validated={rep['data_pipeline_validated']}, "
            f"execution_mode={rep['execution_mode']}, counts={rep['summary_counts']}"
        )
        return 0 if rep["data_pipeline_validated"] else 1

    stage_list = [s.strip() for s in args.stages.split(",") if s.strip()] if args.stages else None
    if not args.all and not args.from_stage and not stage_list:
        parser.error("Specify --all, --from-stage <stage>, --stages <s1,s2>, or --report-only.")

    sync_pg: bool | None = None
    if args.skip_postgres:
        sync_pg = False
    elif args.require_postgres:
        sync_pg = True

    res = run_full_pipeline(
        project_root=args.project_root,
        config_path=args.config,
        from_stage=args.from_stage,
        stages=stage_list,
        sync_postgres=sync_pg,
        dataset_version=args.dataset_version,
    )
    print(
        f"Pipeline finished: status={res['status']}, data_pipeline_validated={res['data_pipeline_validated']}, "
        f"pg_sync_status={res['pg_sync_status']}, pg_run_id={res['pg_run_id']}, counts={res['summary_counts']}"
    )
    return 0 if res["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
