# GridGuard Data Platform Quality & Observability Report

- **Generated (UTC)**: `2026-11-27T18:53:28Z`
- **Production Ready Gate**: `True`
- **Pipeline Success Rate**: `1.0` (`2.919s`)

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

- `features_and_models`: `success` (`2.919s`)
