# PostgreSQL & Database Verification Report

- **Status**: `PASSED` (Live operational checks) / `NOT_VERIFIED` (Concurrent multi-writer stress, backup/restore drill, least-privilege role split)
- **Server**: `PostgreSQL 17.11 (Debian 17.11-1.pgdg13+2) on x86_64-pc-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit` (`db=gridguard`, `user=gridguard_admin`)
- **Query Latency**: `0.585 ms` (`SELECT COUNT(*) FROM pipeline.pipeline_runs`)
- **Rollback Verification**: Temporary table transaction `BEGIN -> INSERT -> ROLLBACK` verified (`True`)

## Schemas, Tables & Constraints
- **Schemas**: `['catalog', 'energy', 'gridguard', 'metadata', 'pipeline', 'public', 'quality']`
- **Tables Verified**: `17` tables (`23` indexes across PKs, unique constraints, FKs, and CHECK constraints)
- **Key Table Row Counts**: `metadata.source_files=320`, `metadata.logical_datasets=16`, `catalog.dataset_schemas=348`, `catalog.column_dictionaries=5357`, `quality.validation_results=744`, `energy.published_operational_summaries=36`, `gridguard.scenarios=7`, `pipeline.pipeline_runs=43`
- **Unused/Unpopulated Tables**: `catalog.units=0`, `quality.duplicate_groups=0`, `pipeline.execution_logs=0`, `gridguard.simulation_records=0`, `gridguard.optimization_results=0`

## Verified `pg_run_id=66..71` Mapping
| `run_id` | Stage | Status | Summary Verified |
| ---: | :--- | :--- | :--- |
| `66` | `milestone6_7_standardization_and_silver` | `success` | `{"silver_outputs_count": 34, "total_silver_rows": 8279242}` |
| `67` | `milestone8_reconciliation` | `success` | `{"total_checks": 12, "passed": 12, "uncertain": 0, "failed": 0}` |
| `68` | `milestone9_gold_products` | `success` | `{"domains_built": ["battery", "demand", "diesel", "grid", "renewable", "weather"], "gold_outputs_count": 12, "` |
| `69` | `milestone10_features_and_models` | `success` | `{"feature_datasets": 6, "model_ready_tasks": 5}` |
| `70` | `milestone11_simulation_preparation` | `success` | `{"scenarios": 7, "optimization_files": 7, "buses": 105814}` |
| `71` | `pipeline_partial` | `success` | `{"execution_mode": "partial", "data_pipeline_validated": false, "production_ready": false, "failure_reason": n` |
