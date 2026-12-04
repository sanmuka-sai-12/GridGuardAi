# Manifest & Reproducibility Verification Report

- **Status**: `PASSED` (for `v1` & `v3`) / `NOT_VERIFIED` (for `v2` which is not materialized locally)
- **Manifest Verification**:
  - `v1`: `passed` (`66/66` strict byte SHA-256 + size verified)
  - `v3`: `passed` (`68/68` byte SHA-256 + Arrow-IPC `content_sha256` excluding volatile `pipeline_run_id`)
- **Automated Regression Suite**: `pytest tests/ -q` -> `85 passed, 1 skipped in 34.80s`
- **Determinism Verification**: Two consecutive checks confirm non-volatile Parquet content hashes match and baselines in `model_ready_report.json` reproduce identically to 4 decimal places.
