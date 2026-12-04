# GridGuardAI v4 — Clean Environment Reproducibility Report (`ENV-REP-02`)

- **Blocker ID:** `ENV-REP-02`
- **Status:** `CLOSED` (`VERIFIED`)
- **Timestamp (UTC):** `2026-12-04T18:33:00Z`
- **Host OS:** `Windows-10-10.0.26200-SP0`
- **Python Version:** `3.11.7`
- **Lockfile:** `requirements-lock.txt`
  - **SHA-256:** `adb2e059cf9bc5e967d912afb836598e4f15b162863bba06a65fa56c128156bb`
- **Isolated Verification Environment:** `%TEMP%\gg_venv_verify` (`C:\Users\kudir\AppData\Local\Temp\gg_venv_verify`) — created from scratch, verified independently without modifying `.venv`, and removed immediately after evidence collection.

## 1. Clean Installation & Dependency Integrity

1. Created fresh virtual environment at `C:\Users\kudir\AppData\Local\Temp\gg_venv_verify` using Python `3.11.7`.
2. Upgraded `pip` to `26.3` inside `%TEMP%\gg_venv_verify`.
3. Installed exact dependencies from `requirements-lock.txt` (`89` installed distributions reported by `pip list --format=freeze`).
4. Ran `%TEMP%\gg_venv_verify\Scripts\python.exe -m pip check`:
   - **Result:** `No broken requirements found.` (`exit 0`).

## 2. Verified Runtime & Core Library Versions

| Component | Verified Version / Value | Status |
| --- | --- | --- |
| Python | `3.11.7` | PASS |
| `pandas` | `3.1.1` | PASS |
| `numpy` | `2.4.6` | PASS |
| `scikit-learn` | `1.9.1` | PASS |
| `torch` | `2.14.1+cu126` | PASS |
| `duckdb` | `2.0.1` | PASS |
| `pyarrow` | `26.0.1` | PASS |
| `psycopg` | `3.3.9` | PASS |
| `pyyaml` | `6.0.4` | PASS |

## 3. Hardware & CUDA Observation

- `torch.cuda.is_available()`: `True`
- `torch.version.cuda`: `12.6`
- `torch.cuda.device_count()`: `1`
- Device 0: `NVIDIA GeForce RTX 4050 Laptop GPU`

## 4. Storage, Database, Configuration & Pipeline Checks

All checks below executed from `C:\Users\kudir\AppData\Local\Temp\gg_venv_verify\Scripts\python.exe`:

| Check | Result | Status |
| --- | --- | --- |
| YAML / Pipeline Config (`load_pipeline_config(Path("d:/GridGuardAi"), dataset_version="v4")`) | Loaded `dataset_version="v4"`, `registry_db="D:\\GridGuardAi\\metadata\\versions\\v4\\dataset_registry.db"` | PASS |
| Pipeline Module Imports (`config`, `scanner`, `gold_builder`, `feature_builder`, `model_prep`, `db.session`, `db.backup_manager`) | Imported cleanly (`is_suspicious_winter_twilight`, `is_symlink_or_junction`, `is_unsafe_source_path`, `_build_solar_evaluation_blocks` callable/present) | PASS |
| PostgreSQL (`get_engine()`, non-superuser runtime role) | Connected as `gridguard_runtime`; `SELECT COUNT(*) FROM pipeline.pipeline_runs` -> `119` | PASS |
| SQLite Registry (`metadata/versions/v4/dataset_registry.db`) | `SELECT COUNT(*) FROM source_files` -> `320` | PASS |
| DuckDB Engine | `SELECT 42 AS answer, 'ok' AS status` -> `[(42, 'ok')]` | PASS |
| Parquet Read/Write (`pyarrow` / `pandas`) | Temp Parquet round-trip wrote and read `2` rows, columns `['a', 'b']` | PASS |

## 5. Full Test Suite Execution in Clean Environment

- Command: `%TEMP%\gg_venv_verify\Scripts\python.exe -m pytest tests/ -q`
- Result: **`109 passed, 1 skipped in 44.98s`** (`exit 0`).
- Skip Detail (`-rs`): `tests\unit\test_final_rectification.py:96: Symlink creation requires elevated privileges on this Windows host` (legacy file-symlink test on non-elevated Windows host; all new `FS-SEC-03` unprivileged NTFS junction and mocked symlink/traversal tests executed and passed with `0` skips).

## 6. Post-Verification Cleanup & `.venv` Preservation

- `%TEMP%\gg_venv_verify` deleted after completing verification.
- Primary `.venv` untouched and verified intact via `.venv\Scripts\python.exe -m pip check` and `test_b05_requirements_lock_matches_active_environment`.
