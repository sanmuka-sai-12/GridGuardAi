# GridGuard Data Platform Quality & Observability Report

- **Generated (UTC)**: `2026-11-27T11:32:16Z`
- **Production Ready Gate**: `True`
- **Pipeline Success Rate**: `1.0` (`1118.077s`)

## Layer Summary
- Source Discovery: `320` files across `9` dataset families
- Bronze & Profiling: `348` tables (`12,496,702` rows, `0` schema changes)
- Cleaning & Quarantine: `12,496,570` accepted, `4` quarantined, `125` exact duplicates removed, `2,280` sentinels normalized, `158,921` outliers flagged
- Silver Standardized: `34` tables (`8,279,242` rows)
- Reconciliation: `10/12 passed (2 uncertain)` (`0` failed)
- SimBench Referential Integrity: `0` failures
- Gold Products: `11` products (`584,090` rows)
- Features & Models: `6` feature tables (`472,588` rows), `5` chronological tasks
- Simulation Scenarios: `7` scenarios + common optimization package

## Stage Execution Timings

- `discovery`: `success` (`12.482s`)
- `ingestion`: `success` (`0.619s`)
- `profiling`: `success` (`215.159s`)
- `validation`: `success` (`32.409s`)
- `cleaning`: `success` (`747.228s`)
- `silver`: `success` (`102.59s`)
- `reconciliation`: `success` (`0.803s`)
- `gold`: `success` (`1.294s`)
- `features_and_models`: `success` (`4.81s`)
- `simulation_prep`: `success` (`0.683s`)
