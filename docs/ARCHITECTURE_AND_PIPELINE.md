# GridGuardAI — Architecture, Pipeline & Data Catalog Guide

- **Repository Root:** `D:\GridGuardAi`
- **Python Environment:** `.venv` (`Python 3.11.7`, locked dependencies in [requirements-lock.txt](file:///D:/GridGuardAi/requirements-lock.txt): `duckdb==2.0.1`, `pandera==0.36.0`, `pyarrow==26.0.1`, `pandas==3.1.1`, `SQLAlchemy==2.1.9`, `alembic==1.20.1`, `scikit-learn==1.9.1`, `xgboost==3.2.0`, `lightgbm==4.7.0`, `catboost==1.2.10`, `torch==2.14.1+cu126`, `networkx==3.6.1`)
- **Database Engine:** Docker container `gridguard-postgres` (`PostgreSQL 17.11`, host port `5433`) + Analytical Parquet/DuckDB lakehouse + SQLite local registries

---

## 1. Repository Structure Overview

```text
D:\GridGuardAi\
├── alembic/                      # PostgreSQL migrations (0e299d0294a7 -> b1c2d3e4f5a6)
├── artifacts/                    # Release verification JSON & assessment outputs
├── backend/                      # FastAPI service (backend/main.py: /, /api/health)
├── catalog/                      # Contracts (catalog/contracts/*.json) & geo/asset dictionaries
├── config/                       # OS ACL read-only baseline v1-v4 config (16 files)
├── config_v5_1/                  # Unified active v5/v5.1/Release A config (36 files)
├── data/
│   ├── raw/                      # Immutable original raw datasets (strict read-only)
│   ├── reference/                # Immutable SimBench & equipment references (read-only)
│   └── versions/{v3,v3.1,v4,v5,v5.1}/  # Isolated medallion versions
├── data_platform/
│   ├── catalog/                  # IMP-01: Unified CSV & PG dataset catalog builder
│   ├── cleaning/                 # Type parsing, unit extraction, dedup, quarantine routing
│   ├── contracts/                # Pandera schema & contract generator
│   ├── db/                       # ORM models (models.py, release_a_models.py) & PG sync
│   ├── discovery/                # Streaming SHA-256 raw file scanner & classifier
│   ├── feature_engineering/      # Gap-aware lag, rolling, calendar & exogenous features
│   ├── ingestion/                # CSV/Excel/PDF/SimBench Bronze Parquet connectors
│   ├── lineage/                  # IMP-02: Source, table DAG, column & code-hash lineage
│   ├── ml_readiness/             # IMP-06: 8-task ModelReady feature, target & leakage audit
│   ├── model_preparation/        # Chronological & cell-grouped split generator + baselines
│   ├── orchestration/            # Pipeline runner & release_a_runner.py
│   ├── profiling/                # Statistical & missingness profiler
│   ├── quality/missing_data/     # IMP-04: Outage-aware missing-data detector & policy engine
│   ├── reconciliation/           # Cross-layer reconciler (18 legacy + 33 Release A checks)
│   ├── registry/                 # SQLite registry manager
│   ├── reporting/                # Integrity audit, semantic audit & pipeline audit
│   ├── simulation_preparation/   # SimBench & microgrid scenario builders
│   ├── standardization/          # Canonical units & UTC/IST timezone normalization
│   ├── transformations/          # Silver & Gold domain builders (India, SimBench, V5/V5.1)
│   └── validation/energy_physics/# IMP-03: 22-rule domain physics validation engine
├── docs/                         # Consolidated 3-file project documentation
├── frontend/                     # React 19 + TypeScript + Vite web interface
├── metadata/
│   ├── catalog/                  # IMP-01 materialized CSVs (5 files)
│   ├── lineage/                  # IMP-02 materialized JSON DAG & validation outputs (5 files)
│   └── versions/{v3..v5.1}/      # Immutable version manifests & SQLite registries
├── reports/release_a/            # JSON gate outputs & 8 task contract JSONs
├── security/                     # RBAC SQL scripts, encrypted backups & ACL audit records
└── tests/                        # Automated pytest suite (unit, physics, temporal, ml_readiness, integration)
```

---

## 2. Pipeline Version Evolution (`v4` → `v5` → `v5.1` → Release A)

| Metric | `v4` Baseline | `v5` Expansion | `v5.1` Hardened |
| :--- | ---: | ---: | ---: |
| Active Raw Files (`data/raw` + `data/reference`) | `320` | `462` | `462` (`462/462` SHA-256 verified) |
| Provenance Entries (`source_provenance.yaml`) | `16` | `16` | **`33`** (`16` v4 + `14` v5/v5.1 + `3` `.nc`) |
| Bronze Tables / Rows | `348` / `12,496,702` | `494` / `91,045,131` | `494` / `91,045,131` |
| Cleaning Accepted Rows | `12,496,570` | `91,034,467` | **`91,034,477`** |
| Silver Tables / Rows | `36` / `8,279,206` | `63` / `86,817,129` | **`67` / `87,085,292`** |
| Gold Tables / Rows | `13` / `587,940` | `13` / `587,940` | **`24` / `4,151,877`** |
| Feature Store Tables / Rows | `6` / `472,543` | `6` / `472,543` | **`10` / `706,398`** |
| `ModelReady` ML Tasks | `5` | `5` | **`8`** |
| Frozen Manifest Artifacts | `72` (`v4`) | `110` (`v5` verified) | **`138`** (`v5.1` verified) |

---

## 3. PostgreSQL Multi-Schema Architecture (`b1c2d3e4f5a6`)

The platform stores operational, catalog, lineage, quality, energy, and simulation records across **6 isolated PostgreSQL schemas** (`24` managed tables total):

- **`metadata`:** `logical_datasets`, `source_files`, `dataset_catalog` *(Release A)*, `source_lineage` *(Release A)*, `transformation_registry` *(Release A)*, `column_lineage` *(Release A)*, `pipeline_run_lineage` *(Release A)*
- **`pipeline`:** `pipeline_runs`, `task_runs`, `execution_logs`
- **`quality`:** `validation_results`, `duplicate_groups`, `quarantine_summaries`, `profiling_summaries`, `missing_data_events` *(Release A)*
- **`catalog`:** `dataset_schemas`, `column_dictionary`, `unit_definitions`
- **`energy`:** `published_operational_summaries`, `equipment_references`
- **`gridguard`:** `scenarios`, `optimization_results`, `simulation_records`

---

## 4. `v5.1` Medallion Layer Inventory

### 4.1 Silver Layer (`67` Tables / `87,085,292` Rows)
- **Baseline `v4` Domain (`36` tables, `8,279,206` rows):** `india/demand/` (`daily_demand`, `daily_peak`), `india/generation/` (`nldc_generation_hourly` `4.07M` rows, `regional_generation_*`), `india/weather/` (`telangana_weather_daily`, `nasa_weather_hourly`), `india/battery/battery_observations` (`367,200` rows), `india/diesel/` (`diesel_plant_inventory`, `diesel_daily_generation` `3.26M` rows), `equipment/` (`pv_inverters`, `pv_modules`, `wind_turbine_power_curves`, diesel curves), and `20` `simbench/` network/profile tables (`471,949` rows).
- **`v5` / `v5.1` Extension Domain (`31` tables, `78,806,086` rows):** `battery_external/` (`zenodo_event_features*`, `battery_alt_observations` `53.52M` rows, `battery_alt_discharge_segments` `9,926`), `equipment_external/` (`nrel_turbine_power_curves` `3,550`, `diesel_c71_datasheet_pages`), `india/generation_external/` (`posoco_solar/wind_daily_regional_mu`, `state_installed_re_capacity_oct2022`), `india/distribution_network/` (`6` Dist-752 feeder/topology tables), `india/grid_sentinel/` (`7` tables incl. `grid_sentinel_hourly_clean` & `grid_sentinel_scada_clean`), `india/smart_meter/` (`ceew_smart_meter_daily`, `ceew_smart_meter_interval` `21.39M` rows), `india/substation_load/godishala_33_11kv_hourly` (`8,760` hrs), `india/grid_outage/cea_daily_power_outages` (`2.66M` rows), and `india/weather_external/` (`open_meteo_era5_hourly` `350,688`, `open_meteo_forecast_archive_hourly` `175,320`).

### 4.2 Gold Layer (`24` Tables / `4,151,877` Rows)
- **Demand (`3`):** `india_demand_daily` (`3,888`), `india_demand_hourly` (`33,432`), `telangana_demand_weather_daily` (`3,887`).
- **Weather (`3`):** `india_weather_hourly` (`51,696`), `india_weather_daily` (`16,554`), `india_weather_external_hourly` (`526,008`).
- **Renewable (`3`):** `india_renewable_observations_hourly` (`33,432`), `india_renewable_modeled_hourly` (`51,696`), `posoco_grid_sentinel_reconciliation` (`2,668`).
- **Battery (`4`):** `battery_operations` (`367,200`), `battery_daily_summary` (`255`), `zenodo_nasa_rw_clean` (`141,455`), `battery_alt_discharge_segments` (`9,926`).
- **Diesel (`3`):** `diesel_fleet_daily` (`24,729`), `diesel_generator_parameters` (`4`), `diesel_generator_50hz_parameters` (`8`).
- **Grid & Outages (`5`):** `simbench_network_summary` (`1,159`), `india_grid_hourly` (`46,728`), `grid_sentinel_scada_15min` (`70,044`), `india_daily_outage_features` (`2,571,131`), `india_outage_daily` (`2,657`).
- **Smart Meter & Substation (`3`):** `ceew_15min` (`147,648`), `ceew_hourly` (`36,912`), `godishala_substation_hourly` (`8,760`).

### 4.3 Causal Feature Store (`10` Tables / `706,398` Rows)
1. `demand_daily_features.parquet` (`3,888`)
2. `demand_hourly_features.parquet` (`33,432`)
3. `solar_features.parquet` (`33,432`)
4. `wind_features.parquet` (`33,432`)
5. `battery_features.parquet` (`367,200`)
6. `simbench_grid_features.parquet` (`1,159`)
7. `grid_sentinel_demand_features.parquet` (`46,728` — 4-metro backward `as-of` ERA5 + `t-1d` domestic CEA outages)
8. `godishala_substation_features.parquet` (`8,760` — `1h`/`24h`/`168h` lags + local lagged weather & electrical telemetry)
9. `ceew_smart_meter_features.parquet` (`36,912` — city-grouped `Bareilly`/`Mathura` load & outage flags)
10. `battery_nasa_rw_features.parquet` (`141,455` — cell-grouped `RW9`–`RW11`)

---

## 5. Improvement 1 & 2 Deliverables: Unified Catalog & Lineage DAG
- **Dataset Catalog (`metadata/catalog/`):**
  - `dataset_catalog.csv` (`125` table rows across `silver`, `gold`, `feature_store`, `model_ready`)
  - `source_registry.csv` (`33` provenance source records)
  - `column_dictionary.csv` (`3,447` inspected column metadata records)
  - `dataset_relationships.csv` (`51` verified cross-layer join/lineage relationships)
  - `dataset_quality_summary.csv` (`125` per-table null & readiness summaries)
- **Lineage DAG & Validation (`metadata/lineage/`):**
  - `source_lineage.json`: `494` ingestion mappings across `462` unique source files (`0` missing SHA-256 hashes)
  - `table_lineage_dag.json`: `582` directed edges linking `67` Silver → `24` Gold → `10` Feature → `8` ModelReady (`0` orphan tables)
  - `column_lineage.json`: `1,729` column-level provenance records
  - `transformation_registry.json`: immutable SHA-256 hashes for all `6` active pipeline code modules and `pipeline.yaml`
