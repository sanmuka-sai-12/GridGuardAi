# GridGuardAI — Supplementary Audit Reports 8–12: Governance, DB/Storage, Performance, Reproducibility & Code Health

---

## Report 8 — Data Governance, Provenance & End-to-End Traceability

| Governance Dimension | Observed Evidence (`2026-12-04`) | Compliance Status |
| :--- | :--- | :--- |
| **Source Ownership, Attribution & URLs** | Zero official download URLs or owning contacts exist in `config/`, `catalog/`, or `metadata/` (`UNVERIFIED` across all `17` datasets). | `FAILED` |
| **Licensing & Access Permissions** | No SPDX or dataset license files exist anywhere in `data/` or `catalog/`. Local filesystem/SQLite/Git controls only (no RBAC). | `UNVERIFIED` |
| **Immutable Raw-Data Enforcement** | Code never writes to `data/raw` or `data/reference`; however Windows Git checkout converted LF→CRLF across `266` raw CSVs (`DEF-001`). | `PARTIALLY VERIFIED` |
| **Quarantine & Correction History** | Non-destructive quarantine exists: `4` rows in `data/quarantine/demand/` + `44` conflict rows (`12` dates) in `data/versions/v3.1/quarantine/gold_demand_daily_conflicts.parquet`; [demand_daily_duplicate_resolution.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/demand_daily_duplicate_resolution.json) documents every dedup decision. | `VERIFIED` |
| **Dataset Version Lifecycle** | `v1` (`66/66` manifest passed), `v2` (`v2_manifest.json` exists, dir not materialized locally), `v3` (`68/68`), `v3.1` (`68/68`), archived lineage JSONs under `metadata/versions/v3.1/` (`4` lineage JSONs). | `VERIFIED WITH CAVEATS` |
| **End-to-End Value Traceability Test** | **Verified empirically via DuckDB (`supp_part1.json`):** Gold `battery_operations` (`2019-02-13 00:00:00`, `pv=0.0`, `soc=60.151469%`) traces directly via Silver `battery_observations.source_file` → **`20190213.csv`**; Gold `india_demand_hourly` (`2021-09-01 00:00:00`, `demand=160,844.39 MW`) traces via Silver `nldc_generation_hourly.{source_file, source_sheet}` → **`September 2021.xlsx :: Sheet1`**. Note: aggregated Gold tables do not embed per-row `source_row_index`, stopping traceability at file/sheet/timestamp grain. | `VERIFIED WITH CAVEATS` |

---

## Report 9 — Database & Storage Audit (PostgreSQL, SQLite, DuckDB & Parquet)

### 9.1 SQLite Registry (`metadata/dataset_registry.db`, `2,048,000` Bytes — Live Verified `2026-12-04`)

| Table Name | Rows | Columns | Primary Key | Foreign Keys & Indexes | Purpose & Integrity Check |
| :--- | ---: | :---: | :--- | :--- | :--- |
| **`logical_datasets`** | `16` | `5` | `dataset_id` | Autoindex | Tracks canonical logical dataset IDs & families (`diesel_equipment` merges PDF+CSV under `1` ID). |
| **`source_files`** | `320` | `16` | `source_file_id` | FK → `logical_datasets.dataset_id`; `6` indexes (`sha256`, `dataset_id`, `family`, `status`) | **Drift:** `266` CSV SHA-256 digests mismatch Windows CRLF disk files (`DEF-001`). |
| **`ingestion_records`** | `348` | `17` | `record_id` | FK → `source_files.source_file_id`; `2` indexes | Maps `320` files → `348` Bronze Parquets (`row_count`, `detected_encoding`, `bronze_output_path`). |
| **`discovery_runs`** | `4` | `8` | `run_id` | — | History of Stage 1 runs (`files_discovered`, `unclassified_count`). |
| **`ingestion_runs`** | `4` | `7` | `run_id` | — | History of Stage 3 runs (`run 4` was `0`-row no-op skip). |
| **`profiling_runs`** & **`schema_snapshots`** | `2` / `348` | `7` / `9` | `run_id` / `snapshot_id` | `2` indexes on `schema_snapshots` | Tracks Stage 4 DuckDB runs (`348` schema fingerprints captured). |

### 9.2 PostgreSQL 17 & Alembic (`0e299d0294a7` — Static Inspected; Live Connection `BLOCKED`)
- **Live Status (`2026-12-04`):** **`BLOCKED`**. Connection to `localhost:5433` raised `psycopg.errors.ConnectionTimeout` (`Docker Desktop Linux Engine` stopped); `v3.1` [pipeline_quality_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/pipeline_quality_report.json#L8) also states `"pg_sync_status": "pending"`. Therefore live DB row counts are **UNVERIFIED**.
- **Static Schema Inventory ([db/models.py](file:///d:/GridGuardAi/data_platform/db/models.py) `308` LOC):** Defines **`17` tables across `6` PostgreSQL schemas** (note: PostgreSQL stores metadata, pipeline runs, quality/validation summaries, catalog dictionaries, and simulation/summary records — **NOT full multi-million-row Parquet copies**):
  1. `metadata` (`2` tables): `logical_datasets` (`5` cols), `source_files` (`16` cols, FK→`logical_datasets`, `uq_source_files_relative_path`, `2` indexes)
  2. `pipeline` (`3` tables): `pipeline_runs` (`6` cols), `task_runs` (`8` cols, FK→`pipeline_runs`), `execution_logs` (`6` cols, FK→`pipeline_runs`)
  3. `quality` (`4` tables): `validation_results` (`9` cols), `duplicate_groups` (`5` cols), `quarantine_summaries` (`7` cols), `profiling_summaries` (`11` cols, `uq_profiling_table_hash`)
  4. `catalog` (`3` tables): `dataset_schemas` (`9` cols, `uq_catalog_table_fingerprint`), `column_dictionaries` (`10` cols, `uq_catalog_col_dict`), `units` (`4` cols)
  5. `energy` (`2` tables): `published_operational_summaries` (`6` cols), `equipment_references` (`5` cols)
  6. `gridguard` (`3` tables): `scenarios` (`5` cols), `optimization_results` (`8` cols, FK→`scenarios`), `simulation_records` (`8` cols, FK→`scenarios`)

### 9.3 DuckDB & Parquet Storage Architecture (Live Verified)
- **File Counts & Sizes:** `926` total `.parquet` files across `data/` (`348` Bronze `616.56 MB`, `348` Cleaned `656.24 MB`, `34` Silver v3.1 `400.7 MB`, `12` Gold v3.1 `26.55 MB`, `6` Features v3.1 `44.51 MB`, `15` Model-Ready v3.1, plus `v3` & default root copies).
- **Partitioning & Compression:** **Single-file per logical table/source** (no Hive-style directory partitioning; large tables e.g. `nldc_generation_hourly`, `battery_operations` split across multiple internal Parquet Row Groups, e.g. `3` row groups in `battery_operations`). **Compression = `SNAPPY` universally verified** via `pyarrow.parquet` metadata.
- **Cross-Storage Consistency:** Bronze/Cleaned/Silver/Gold Parquets and SQLite (`348` records) agree on dataset topology (`266` raw CSV hash drift only). PostgreSQL live consistency = **`BLOCKED`**.

---

## Report 10 — Performance, Resource Utilization & Scalability Estimates

All timings and peak Python allocations below were measured **live and non-destructively on `2026-12-04`** (alongside recorded `v3.1` stage timings from [pipeline_quality_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/pipeline_quality_report.json)).

### 10.1 Measured Execution & Query Benchmarks

| Benchmark / Stage Operation | Scope | Measured Time | Peak Python Memory / Engine | Observations |
| :--- | :--- | ---: | :--- | :--- |
| **`v3.1` Stages 10–16 Recorded Runtime** | `silver` (`46.565s`), `reconciliation` (`0.642s`), `gold` (`0.842s`), `features_and_models` (`9.975s`), `simulation_prep` (`0.221s`) | **`58.245s`** | Sequential single-process | **Bottleneck:** `silver` accounts for **`79.9%`** of total runtime (`CHETNA 3.25M` + `29 NLDC .xlsx` / `4.07M` rows). |
| **DuckDB Full Scan `nldc_generation_hourly.parquet`** | `4,075,224` rows × `24` cols | **`0.034s`** | Out-of-core C++ vectorized | Sub-40ms columnar scan (`AVG`/`MAX`/`COUNT`). |
| **DuckDB Full Scan `diesel_daily_generation.parquet`** | `3,256,434` rows × `27` cols | **`0.0086s`** | Column pruning C++ vectorized | Reads only projected column (`actual_mwh`). |
| **DuckDB Full Scan `battery_operations.parquet`** | `367,200` rows × `17` cols | **`0.0053s`** | Column pruning | Near-instantaneous analytics. |
| **DuckDB Spatial FK Join `Node` ⋈ `Line`** | `105,814` × `34,772` rows | **`0.0139s`** | Hash join | SimBench graph verification takes `< 15 ms`. |
| **PyArrow `.to_pandas()` on `battery_operations`** | `367,200` rows × `17` cols | **`1.0404s`** | **`27.13 MB`** (`tracemalloc`) | Materializing full DataFrames is ~**196× slower** than DuckDB SQL! |
| **Live Pytest Suite (`2026-12-04`)** | `86 passed, 1 skipped` | **`29.44s`** | Sequential pytest | Synthetic + integration coverage. |

### 10.2 Concurrency & Extrapolated Scaling Behavior (Estimates Explicitly Labeled)
- **Current Architecture:** Strictly **sequential** across files and stages (Python `for` loops over DataFrames in `cleaning`, `silver_builder`, `gold_builder`, `feature_builder`; no `multiprocessing` or Dask pool). Incremental skipping works only in Stage 3 (`ingestion`) via SQLite SHA-256 check (`run 4`: `0.8s` for `320` skipped files).
- **Scaling Estimates (Extrapolated from measured single-thread bottlenecks, assuming linear Pandas/openpyxl scaling):**
  - **At `5 GB` raw (~4× current `1.24 GB`):** Sequential Excel (`openpyxl`) + Pandas `silver_builder` would scale to **~`3–4 min`** (`silver` + `cleaning`), remaining viable on `16 GB` RAM provided chunking (`batch_size`) stays active in `engine.py` & `validator.py`.
  - **At `10 GB+` raw (~8–10×):** Full-table Pandas `pd.concat` operations inside `silver_builder.py` (especially `nldc_generation_hourly` if reaching `30M+` rows in Pandas vs Arrow) risk **OOM / multi-GB RAM spikes (> `8–12 GB`)** and **>`10 min`** sequential bottleneck unless migrated from eager Pandas DataFrames to pure DuckDB SQL `COPY ... TO ... (FORMAT PARQUET)` streaming.

---

## Report 11 — Error Handling, Failure Modes & Reproducibility Audit

| Scenario | Implemented Behavior (`data_platform/`) | Verification / Test Evidence | Assessment |
| :--- | :--- | :--- | :--- |
| **Partial Ingestion Failure** | `_check_ingestion` fail-stop halts `run_full_pipeline` if `files_failed > 0`; SQLite logs failed record (`ingestion_status='failed'`). | Verified in `test_milestone2_ingestion.py` & `test_phase1_hardening.py`. | **Verified** |
| **Corrupted CSV / Malformed Sheet** | `csv_connector` tries fallback encodings (`utf-8`, `cp1252`, `latin1`); `missing_values.py` routes invalid essential rows to `quarantine/`. | Tested synthetically; real-world malformed `January 2024...xlsx` cleanly quarantined `4` rows. | **Verified** |
| **Schema Drift** | `schema_snapshots` computes fingerprint & records `evolution_status`; `pandera_contracts` rejects mismatched required types/columns. | Verified (`test_milestone3_profiling_schema.py`, `test_milestone4_contracts.py`), **skipped when partial runs bypass Stages 4–5**. | **Verified with Caveats** |
| **Partial / Interrupted Parquet Write** | Stages write `.tmp` file then atomically rename via `os.replace()` + `atomic_write_text()`. | Verified (`test_phase4_integrity.py`). | **Verified** |
| **PostgreSQL Outage** | When `sync_postgres=True` and DB down, raises `PostgresSyncError` (`pipeline_runner.py` records failure); when `sync_postgres=None` / `False`, writes `"pg_sync_status": "pending"`. | Live outage on `2026-12-04` surfaced cleanly as `OperationalError` / `"pending"`. | **Verified** |
| **Idempotent Reruns & Resume** | Stage 3 skips unchanged SHA-256 files (`files_skipped_incremental=320`); `--from-stage` resumes downstream; **Defect:** Stage 3 overwrites global `metadata/ingestion_report.json` with `0` rows (`DEF-015`). | Observed directly in `metadata/ingestion_report.json`. | **Partially Verified** |
| **Version Restore & Determinism** | Each release writes to isolated `data/versions/<ver>/`; Arrow IPC `content_sha256` excludes volatile `pipeline_run_id` (`v1=66/66`, `v3=68/68`, `v3.1=68/68`). | Live CLI `--verify` passed (`2026-12-04`); **broken across OS checkouts for raw CSVs (`266` CRLF drift, `DEF-001`) and `v2` directory absent**. | **FAILED Cross-OS Raw Determinism** |

---

## Report 12 — Full Codebase & Dependency Audit (`67` Python Modules, `12,266` LOC)

Audited via Python `ast` + regex inspection across all `67` files in `data_platform/` (`274` functions) and [requirements-lock.txt](file:///d:/GridGuardAi/requirements-lock.txt).

### 12.1 Structural Code Metrics
- **Circular Imports:** **`0`** detected across the entire module dependency graph.
- **Bare `except:` Clauses:** **`0`** detected (`0` broad blind catches hiding `KeyboardInterrupt`/`SystemExit`).
- **Hardcoded Absolute OS Paths (`C:\`, `D:\`, `/home/`):** **`0`** found (`config.py` resolves dynamically from `project_root`).
- **TODO / FIXME Debt Comments:** **`0`** found.
- **Type Annotations:** **`272 / 274` (`99.27%`)** functions declare return type annotations (only `2` lack them).
- **Logging vs `print()`:** Structured JSON/redacting logger ([logging_utils.py](file:///d:/GridGuardAi/data_platform/logging_utils.py)) covers pipeline internals; `20` `print()` statements remain purely in CLI entrypoint wrappers (`run_*.py`, `versioning.py`, `*_audit.py`).
- **Dependency Stack (`requirements-lock.txt`):** `59` pinned packages (`pandas==3.1.1`, `duckdb==2.0.1`, `pyarrow==26.0.1`, `pandera==0.36.0`, `SQLAlchemy==2.1.9`, `psycopg==3.3.9`, `alembic==1.20.1`, `openpyxl==3.1.5`, `xlrd==2.0.2`, `pymupdf==2.2`) — modern supported versions, no deprecated Python `2.x` or `pkg_resources` usage.

### 12.2 File Disposition Register (`Retain / Correct / Merge / Obsolete`)

| Disposition | Target Files / Folders | Specific Audit Finding & Rationale |
| :--- | :--- | :--- |
| **RETAIN (Core Healthy Modules)** | `config.py` (`372`), `discovery/scanner.py` (`286`), `registry/sqlite_registry.py` (`598`), `ingestion/{base,runner,csv,excel}_connector.py`, `profiling/*`, `validation/*`, `cleaning/{missing_values,deduplication,anomalies,engine}.py`, `versioning.py` (`347`), `reporting/{integrity_audit,semantic_audit,pipeline_audit}.py`, `db/*` | Well-factored, typed, atomic-write protected, zero circular imports. |
| **CORRECT (High/Medium Defects)** | [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml), [.gitattributes](file:///d:/GridGuardAi/.gitattributes), [silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py), [reconciler.py](file:///d:/GridGuardAi/data_platform/reconciliation/reconciler.py), [model_prep.py](file:///d:/GridGuardAi/data_platform/model_preparation/model_prep.py), [sim_prep.py](file:///d:/GridGuardAi/data_platform/simulation_preparation/sim_prep.py), [observability.py](file:///d:/GridGuardAi/data_platform/reporting/observability.py), [pdf_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/pdf_connector.py) | Fix duplicate YAML key `quality_reports_dir`; add CSV LF rules; ffill `DOD(%)`; fix CEA parser, CHETNA state & `unit` string `'0.0'` vs `'0'`; align `reconciler.py` battery balance sign; deduplicate `solar_clean_mw`; emit versioned `simulation_report.json`; preserve ingestion history; add PDF page/size cap. |
| **MERGE / CONSOLIDATE** | `ingestion/simbench_connector.py` (`11` lines); `run_discovery.py`..`run_simulation_prep.py` (`10` thin CLI shims, `19–87` lines each); [prefect_flow.py](file:///d:/GridGuardAi/data_platform/orchestration/prefect_flow.py) (`79` lines, unreferenced) | `simbench_connector.py` is 11 lines delegating to CSV connector; `prefect_flow.py` duplicates `pipeline_runner.py` and is currently unreferenced by code/tests. |
| **OBSOLETE / EMPTY PLACEHOLDERS** | `data_platform/deduplication/`, `data_platform/integration/`, `data_platform/lineage/`, `data_platform/quality/` (`0` files each) | Empty placeholder folders left over from early scaffolding after code moved into `cleaning/`, `reconciliation/`, `reporting/`, and `validation/`. Also prune/archive unused `v2_manifest.json` pointer if `v2` is superseded. |
