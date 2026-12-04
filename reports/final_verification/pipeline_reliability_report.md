# Pipeline Reliability & Fault-Tolerance Report

- **Status**: `WARNING` (Unit/integration paths verified via 85 pytest cases; stress/failure modes partially unverified)
- **Verified Mechanisms**:
  - Atomic Bronze/Parquet publication (`atomic_output_path`, `os.replace`) and path traversal guard verified by unit tests.
  - Legacy read-only SQLite registry guarded against missing `is_active` column (`sqlite_registry.py`).
  - Partial stage recovery tested and verified (`run_full_pipeline` stages `silver..reporting`).
  - Critical reconciliation gate (`_check_reconciliation`) blocks Gold publication if `failed > 0`.
- **Untested (`NOT_VERIFIED`) Operational Scenarios**: Multi-process run locking under concurrent orchestrators, disk-full mid-write recovery beyond atomic rename, PostgreSQL mid-run container disconnect retry/backoff limits, and dead-letter automated alerting.
- **Reporting Nuance Observed**: In partial v3 runs (`pipeline_quality_report.json`), `data_pipeline_validated=False` and `pg_sync_status="pending"` are recorded inside `reporting` before final `pipeline_runs` commit (`pg_run_id=71`, `pg_sync_status="synced"`), and `simulation_scenarios` counter in master report reads `0` despite `7` scenarios synced (`pg_run_id=70`).
