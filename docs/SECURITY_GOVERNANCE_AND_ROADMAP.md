# GridGuardAI — Security, Governance, Limitations & Roadmap

---

## 1. Database & Infrastructure Security Posture

### 1.1 PostgreSQL Least-Privilege RBAC (`security/sql/001_roles_and_schema_privileges.sql`)
Connected via Docker container `gridguard-postgres` (`PostgreSQL 17.11`, port `5433`, Alembic head **`b1c2d3e4f5a6`**):
- **`gridguard_migrator`:** `NOSUPERUSER`; owns all `6` schemas, `24` tables, and sequences; executes DDL via `ALEMBIC_DATABASE_URL`.
- **`gridguard_runtime`:** `NOSUPERUSER`; `SELECT, INSERT, UPDATE` + sequence `USAGE` across all `6` schemas; `0` `DELETE`, `TRUNCATE`, or `DDL` privileges.
- **`gridguard_ingest`:** `NOSUPERUSER`; write access scoped strictly to `metadata`, `quality`, `catalog`, and `pipeline` (**0 access** to `energy` and `gridguard`).
- **`gridguard_readonly`:** `NOSUPERUSER`; `SELECT`-only across all `6` schemas + `public.alembic_version`.

### 1.2 Filesystem Hardening, CSV Validation & Encrypted Backups
- **Binary & Magic-Byte Guard (`csv_connector.py`):** Rejects NUL bytes, PDF, ZIP, PNG, OLE2, and PE binaries prior to ingestion while preserving legitimate UTF-8 BOM and Latin-1 CSVs.
- **Symlink & Traversal Guard (`config.py`, `scanner.py`):** Rejects `../` path escapes, symlinks, and Windows NTFS junctions.
- **Windows Read-Only ACL Protection (`icacls`):** [config](file:///D:/GridGuardAi/config), [data/raw](file:///D:/GridGuardAi/data/raw), and [data/reference](file:///D:/GridGuardAi/data/reference) are hardened (`Authenticated Users` stripped; runtime user `RX`-only) and verified directly by [test_security_phase1.py](file:///D:/GridGuardAi/tests/unit/test_security_phase1.py). *(Because `config/` is OS write-protected, active v5/v5.1/Release A YAMLs are consolidated inside `config_v5_1/`.)*
- **Encrypted Backups:** `backup_manager.py` uses `aes-256-cbc-pbkdf2-sha256-100k` with SHA-256 manifests and verified isolated PostgreSQL + SQLite restore drills (`backup_20261205T191300Z_36e5ad`).

---

## 2. Governance, Licensing & Known Scientific Limitations

### 2.1 Source Provenance (`config_v5_1/sources/source_provenance.yaml` — `33` Entries)
- **Verified Local Attributions:** `external_battery_alt_aging` (`MIT License Copyright 2019 PML @ UCF`), `external_battery_nasa_rw` (`https://github.com/nimrishog/NASA-RW-Battery-Dataset-`, `SHA256SUMS.txt`), `india_ceew_smart_meters` (`CEEW - ReadMe.txt`, Agrawal/Mani/Jain/Ganesan), and `equipment_diesel_cat_c71_pdfs` (`LEHE0709-06` / `LEHE0711-08`).
- **Explicit `UNVERIFIED` External Metadata:** All `16` v4 baseline sources and external Indian grid/weather workbooks without verified upstream DOIs/licenses on disk explicitly record `official_url: UNVERIFIED` and `license_status: UNVERIFIED` (zero fabricated URLs).

### 2.2 Documented Limitations
1. **SOL-001 Nighttime Positive Solar (`v5.1` Gold):** `india_renewable_observations_hourly.parquet` retains `10,454` rows with `solar_mw > 0` during `astronomic_night_flag = True` (peaking at `64,300.61 MW`).
2. **NASA RW SOH Protocol Step Counter:** `nasa_battery_soh_cell_grouped` includes cumulative protocol counters (`mat_step_index`, `event_order_type`) that correlate `-0.97` with `soh_percent` under repeated test cycling.
3. **Anomaly Detection Label Scope:** `battery_features` / `anomaly_detection` contains `0` confirmed hardware faults (`has_confirmed_fault_labels=False`); target reproduces statistical telemetry outliers only.
4. **National Forecasts & Weather Spatial Proxy:** `demand/solar/wind/renewable_forecasting` pair All-India NLDC MW with single-cell Hyderabad NASA POWER MERRA-2 (`is_proxy_weather=True`). By contrast, `grid_sentinel_demand_forecasting` pairs national hourly demand with 4-metro ERA5 weather + `t-1d` CEA outages (`RMSE -35.1%`).
5. **Open-Meteo Forecast Lead Times:** Source CSVs lack run initialization times, so `forecast_horizon_verified = False`.
6. **Battery Operations Site & DoD:** `battery_operations.parquet` daily midnight `depth_of_discharge_pct` measures cumulative daily DoD swing rather than `100 - state_of_charge_pct` (which matches `instantaneous_dod_pct`); physical site identity remains `unverified`.
7. **Dist-752 & SimBench Scope:** Static network/OPF topology tables (`simulation_reference_only = True`); `pandapower` AC OPF convergence verification and NetCDF (`3` `.nc` files) sandbox inspection remain separate follow-up tasks.

---

## 3. Automated Test & Release Verification Status (`2026-12-06`)
- **Full Pytest Suite (`python -m pytest -q`):** **`125 passed, 1 skipped`** (single skip is Windows Dev Mode `os.symlink` privilege in `test_final_rectification.py`)
- **Dedicated Release A Suites:** `8 / 8 passed` (`tests/unit/test_release_a_catalog_and_lineage.py`, `tests/physics/test_release_a_energy_physics.py`, `tests/unit/test_release_a_missing_and_reconciliation.py`, `tests/ml_readiness/test_release_a_leakage_audit.py`)
- **Frozen Manifest Verification (`data_platform.versioning`):** `v5` = **`passed (110/110)`** · `v5.1` = **`passed (138/138)`**
- **PostgreSQL Live Sync (`metadata.*`, `quality.*`):** `dataset_catalog=125`, `source_lineage=494`, `column_lineage=1,925`, `missing_data_events=395`, `pipeline_run_lineage=1`

---

## 4. 20-Improvement Engineering Roadmap Status

| Release | Scope | Improvements | Status |
| :--- | :--- | :--- | :--- |
| **Release A + Audit 6** | Catalog, Lineage, Energy Physics, Missing-Data Intelligence, Cross-Layer Reconciliation, 8-Task Leakage Audit | **1–6** | **IMPLEMENTED & VERIFIED** (`IMP-01/02/04/05 PASS`; surfaced real `v5.1` defects in `IMP-03 SOL-001` & `IMP-06 NASA step-index leakage`) |
| **`v5.2` Remediation Gate** | Zero nighttime `solar_mw` on `astronomic_night_flag=True`; drop `mat_step_index` & `event_order_type` from NASA predictors; re-verify `release_a_runner` | Remediation | **RECOMMENDED NEXT STEP BEFORE PHASE B** |
| **Release B** | Multi-horizon forecasting (`1h`/`6h`/`24h`), fair ML model benchmarks (Persistence/Seasonal/Ridge/RF/GBDT), DL sliding-window sequence builder (LSTM/GRU/TCN/TFT), probabilistic quantile intervals | **7–10** | Planned after `v5.2` clearance |
| **Release C & D** | Unified asset registry, battery SOH/efficiency intelligence, weather issue-time alignment, SimBench bus/line mapping, MILP/QUBO/QAOA digital-twin optimization & test automation | **11–20** | Planned after Release B |
