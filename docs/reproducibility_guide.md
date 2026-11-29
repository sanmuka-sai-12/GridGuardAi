# GridGuardAI Reproducibility & Operations Guide

## 1. Environment & Dependencies
- **Python:** `3.12+` (verified in `.venv`).
- **Core Runtime (`requirements.txt`) & Pinned Lock (`requirements-lock.txt`):** `fastapi`, `uvicorn`, `pandas`, `numpy`, `pyarrow`, `duckdb`, `pandera`, `openpyxl`, `xlrd`, `pymupdf`, `pyyaml`, `pydantic`, `python-dotenv`, `sqlalchemy`, `psycopg[binary]`, `alembic`, `tqdm`, `rich`, `loguru`, `pytest`. Use `pip install -r requirements-lock.txt` for exact pinned reproduction.
- **Optional Simulation Dependencies (not installed in `.venv`):** `pandapower`, `simbench` (required only for live AC power-flow execution).
- **Dependency Health Check:**
  ```powershell
  .venv\Scripts\python.exe -m pip check
  ```

## 2. Reproducing v2 Datasets
```powershell
.venv\Scripts\python.exe -m data_platform.run_pipeline --stages silver,reconciliation,gold,features_and_models,reporting --dataset-version v2 --skip-postgres
```

## 3. Verification Commands
```powershell
# Verify frozen v1 hashes (66/66)
.venv\Scripts\python.exe -m data_platform.versioning --verify-v1

# Run v2 audits
.venv\Scripts\python.exe -m data_platform.reporting.pipeline_audit --dataset-version v2
.venv\Scripts\python.exe -m data_platform.reporting.semantic_audit --dataset-version v2
.venv\Scripts\python.exe -m data_platform.reporting.integrity_audit --dataset-version v2

# Run full regression suite
.venv\Scripts\python.exe -m pytest -q
```

## 4. Isolated PostgreSQL Integration Test Procedure (Pending Live Execution)
1. Configure `.env` from `.env.example` with a strong `POSTGRES_PASSWORD`.
2. Start PostgreSQL bound to localhost: `docker compose up -d postgres`.
3. Run Alembic migrations against an isolated test DB: `.venv\Scripts\alembic.exe upgrade head`.
4. Verify connectivity (`SELECT 1`) via `is_postgres_available()` and run `register_pipeline_run_pg(..., required=True)`.
5. Back up / restore via `pg_dump -U gridguard_admin -h 127.0.0.1 -p 5433 gridguard > backup.sql`.
