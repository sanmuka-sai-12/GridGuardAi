# GridGuardAI

**GridGuardAI** is a hybrid quantum-classical microgrid resilience platform combining physics-validated energy telemetry, AI forecasting and anomaly detection, SimBench/752-bus grid modeling, and downstream MILP/QAOA optimization readiness.

All project documentation is consolidated into **4 authoritative Markdown guides** under `docs/`:

| Document | Coverage |
| :--- | :--- |
| [ARCHITECTURE_AND_PIPELINE.md](file:///D:/GridGuardAi/docs/ARCHITECTURE_AND_PIPELINE.md) | Repository layout, tech stack, `v4`→`v5`→`v5.1` pipeline architecture, PostgreSQL 6-schema/24-table DDL, Dataset Catalog (`125` tables), End-to-End Lineage DAG (`462` raw files → `8` ModelReady tasks), Backend/Frontend/Optimization scope |
| [DATA_QUALITY_PHYSICS_AND_AUDIT_REPORT.md](file:///D:/GridGuardAi/docs/DATA_QUALITY_PHYSICS_AND_AUDIT_REPORT.md) | Complete `v5.1` hardening fixes, Release A Energy Physics Engine (`22` rules, `SOL-001` nighttime solar discovery), Missing-Data Intelligence (`395` classified signals), Cross-Layer Energy Integrals (`33/33 PASS`), and the 8-Task ModelReady Leakage Audit |
| [SECURITY_GOVERNANCE_AND_ROADMAP.md](file:///D:/GridGuardAi/docs/SECURITY_GOVERNANCE_AND_ROADMAP.md) | PostgreSQL 4-role least-privilege RBAC (`b1c2d3e4f5a6`), AES-256 encrypted backups & Windows read-only ACL hardening, `33`-source Governance Registry & Known Limitations, Pytest, and the 20-Improvement Roadmap Status |
| [ML_COMPLETE_REPORT.md](file:///D:/GridGuardAi/docs/ML_COMPLETE_REPORT.md) | Complete Classical ML Report (`M0–M11`, `v5.2-ml-1.0`): dataset mapping, `12` YAML contracts, causal feature engineering, M4/M5 benchmarks, M6 anomaly detection (`is_confirmed_fault=False`), M7 conformal uncertainty (`P10`/`P50`/`P90`), M8 backtesting, 7 M9 R&D studies (Solar P90 & Battery SOH), SHA-256 Registry & `EnergyPredictor` API |

---

## Quickstart & Key Commands (Windows PowerShell)

### 1. Environment & Database Migrations
```powershell
.\.venv\Scripts\Activate.ps1
# Verify PostgreSQL schema revision (requires Docker container gridguard-postgres running on port 5433)
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### 2. Run Release A + ModelReady Leakage Audit Suite
Runs Improvements 1–6 (Dataset Catalog, Lineage DAG, Energy Physics Engine, Missing-Data Intelligence, Cross-Layer Reconciliation, and 8-Task Leakage Audit) against the frozen `v5.1` baseline while preserving `v5` (`110/110`) and `v5.1` (`138/138`) manifests:
```powershell
.\.venv\Scripts\python.exe -m data_platform.orchestration.release_a_runner
```

### 3. Verify Immutable Release Manifests & Integrity Audit
```powershell
.\.venv\Scripts\python.exe -m data_platform.versioning --verify v5
.\.venv\Scripts\python.exe -m data_platform.versioning --verify v5.1
.\.venv\Scripts\python.exe -m data_platform.reporting.integrity_audit --dataset-version v5.1
```

### 4. Run Full Automated Test Suite & ML Subsystem CLIs
```powershell
.\.venv\Scripts\python.exe -m pytest tests/ ml/tests/ -rs -q
.\.venv\Scripts\python.exe -m ml.scripts.validate_release
```
*(End-to-end training & R&D scripts: `python -m ml.scripts.train_all` and `python -m ml.scripts.evaluate_all`)*

### 5. Backend & Frontend Applications
- **FastAPI Backend:** [backend/main.py](file:///D:/GridGuardAi/backend/main.py) (serves `/` and `/api/health`, CORS configured for `localhost:5173`)
- **React 19 + Vite Frontend:** [frontend/package.json](file:///D:/GridGuardAi/frontend/package.json) (`npm run dev`, `npm run build`, `npm run lint`)

---

## Current Verification Snapshot (`2026-12-06`)
- **Configuration Directories (`2`):** Locked baseline [config](file:///D:/GridGuardAi/config) (`16` files, OS read-only ACL hardened) + Unified active [config_v5_1](file:///D:/GridGuardAi/config_v5_1) (`36` files).
- **Immutable Manifests:** `v5` = `passed (110/110)` · `v5.1` = `passed (138/138)` · **`v5.2` remediated manifest:** [v5.2_manifest.json](file:///D:/GridGuardAi/metadata/versions/v5.2_manifest.json)
- **Alembic PostgreSQL Schema:** `c2d3e4f5a6b7 (head)` across `6` schemas (`catalog`, `energy`, `gridguard`, `metadata`, `pipeline`, `quality`)
- **Active `v5.2` Release Gate (`15/15` automated checks + full `pytest`):** **[V5_2_RELEASE_GATE_REPORT.md](file:///D:/GridGuardAi/reports/v5_2/V5_2_RELEASE_GATE_REPORT.md)**
  - `IMP-01` Catalog (**PASS**: `125` tables, `33` sources, `3,447` columns)
  - `IMP-02` Lineage (**PASS**: `0` orphans across `67` Silver → `24` Gold → `10` Features → `8` ModelReady)
  - `IMP-03` Energy Physics (**v5.2 CLEAN — `0 INVALID`**: `19 PASS`, `4 VALID_EVENT`, `4 SUSPICIOUS`; `SOL-001..SOL-006` all **PASS** across `33,432` hours)
  - `IMP-04` Missing-Data Intelligence (**PASS**: `395` signals classified, `16` outage/structural categories protected from silent zero-fill)
  - `IMP-05` Cross-Layer Energy Reconciliation (**PASS**: `33/33` checks passed)
  - `IMP-06` 8-Task ModelReady Audit (**v5.2 CLEAN — `0 FAIL_LEAKAGE_DETECTED`**: `3 PASS_CLEAN` incl. `nasa_battery_soh_cell_grouped` with `21` audited physics features, `5 PASS_WITH_CAVEATS`)
