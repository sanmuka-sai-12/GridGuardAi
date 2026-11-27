# GridGuardAi — Data Engineering Pipeline Technical Review

**Document Purpose**: Complete technical reference covering architecture, data flow, engineering techniques, quality gates, schemas, verification metrics, and usage for the 12-milestone automated **GridGuardAi** Data Engineering Platform.

---

## 1. Executive Summary

- **Platform Status**: **100% Complete (`12 / 12` Milestones, `20` Logical Stages)**
- **Production Readiness Gate**: **`True`** (verified via end-to-end `python -m data_platform.run_pipeline --all` and `15/15` automated `pytest` checks)
- **Source Footprint**: `320` immutable source files (`1.24 GB`) spanning **CSV (`288`)**, **Excel (`30`: `.xlsx`/`.xls`)**, and **PDF (`2`)** across `16` logical datasets in `9` families.
- **Scale Processed**: `348` ingested Bronze tables (`12,496,702` rows) → `12,496,570` accepted cleaned rows (`99.9989%`) → `34` standardized Silver tables (`8,279,242` rows) → `11` Gold domain products (`584,090` rows) → `6` feature tables (`472,588` rows) + `5` ML tasks + `7` resilience scenarios + shared `optimization_input/*.json`.
- **Core Rule**: **SimBench** (German benchmark grid) and **India** operational datasets (NLDC demand/solar/wind, Telangana ERA5, NASA POWER, CHETNA diesel, BESS telemetry) remain **strictly separated** across every layer.

---

## 2. System Architecture & Technology Stack

Instead of monolithic scripts or overloading an OLTP database with raw telemetry, GridGuard separates responsibilities across four tiers:

| Layer / Tool | Responsibility | Why Used |
| --- | --- | --- |
| **Immutable Source Layer** (`data/raw/`, `data/reference/`) | Original raw CSV, Excel, SimBench, and PDF datasheets | Never overwritten; tracked via streaming SHA-256 checksums |
| **Parquet + PyArrow (`Snappy`)** | Bronze, Cleaned, Silver, Gold, Feature, Model, and Simulation storage | Columnar compression (`261 MB` Silver stays fast), preserves exact schemas |
| **DuckDB (in-memory SQL)** | Profiling, SimBench FK checks, reconciliation, Silver/Gold/Feature aggregations | Vectorized out-of-core analytical joins over millions of rows |
| **Pandera + YAML Configs** (`config/`) | Schema contracts, cleaning rules, unit mappings, dataset classification | Zero hardcoded per-file scripts; declarative rule changes |
| **SQLite + PostgreSQL 17 (Docker) + Alembic** | File manifests, incremental hashes, pipeline run audit, quality metrics, catalog, energy summaries, scenarios | Fast ACID persistence for FastAPI, optimization, and observability |
| **Git LFS** (`.gitattributes`) | Tracks files `> 100 MB` (`CHETNA_Power_Plants_daily.csv`, `nldc_generation_hourly.parquet`) | Complies with GitHub size rules |

---

## 3. End-to-End Pipeline Flow

```mermaid
flowchart TD
    S0["Immutable Sources: data/raw + data/reference (320 files, 1.24 GB)"]
    M1["Milestone 1: Discovery & Dual Registry\nStreaming SHA-256 -> manifest.csv/.json + SQLite + PG metadata"]
    M2["Milestone 2: Incremental Bronze Ingestion\nCSV / Multi-sheet Excel / SimBench / PDF -> 348 Parquet + .metadata.json"]
    M3["Milestone 3: Schema Discovery & DuckDB Profiling\n348 profiles + 9 schema JSONs + Drift detection"]
    M4["Milestone 4: Pandera Contracts & SimBench Integrity\nYAML contracts (345/348 pass) + 13/13 SimBench FK checks"]
    M5["Milestone 5: 4-Stage Cleaning Engine\nStructural -> Missing/Sentinels -> Deduplication -> Outliers & Quarantine"]
    M67["Milestones 6-7: Standardization & Silver Layer\nUnits + Timestamps + Domains -> 34 Silver Parquets (8.28M rows)"]
    M8{"Milestone 8: Engineering\nReconciliation Gate\n12 Checks (0 Failed)"}
    M9["Milestone 9: 6 Gold Energy Products\ndemand | weather | renewable | battery | diesel | grid"]
    M10["Milestone 10: Features & Model Preparation\n6 Feature tables + 5 Chronological Splits + Leakage Removal + Baselines"]
    M11["Milestone 11: Simulation & Common Optimization Input\nSimBench Digital Twin + India Scenarios + 7 Scenarios + 7 JSONs"]
    M12["Milestone 12: Master Reporting & PostgreSQL Audit\npipeline_quality_report + pipeline_lineage + pipeline.task_runs"]

    S0 --> M1 --> M2 --> M3 --> M4 --> M5 --> M67 --> M8
    M8 -- "Pass (0 failed)" --> M9
    M8 -- "Fail (>0 critical failures)" --> HALT["HALT Downstream Publication\nLog Failure & Keep Evidence"]
    M9 --> M10 --> M12
    M9 --> M11 --> M12
```

---

## 4. Detailed Stage-by-Stage Walkthrough & Techniques

### Milestone 1 — Foundation, Source Discovery & Dual Registry
- **Modules**: `data_platform/config.py`, `data_platform/discovery/scanner.py`, `data_platform/registry/sqlite_registry.py`, `data_platform/run_discovery.py`
- **Config**: `config/pipeline.yaml`, `config/sources/dataset_classification.yaml`
- **Techniques**:
  1. **Streaming SHA-256 Hashing**: Reads files in `1 MB` chunks (`checksum_chunk_size_bytes: 1_048_576`) to avoid loading large files (`277.68 MB` CSV) into RAM.
  2. **Glob Pattern Classification**: Maps every relative path against YAML rules into `16` logical datasets across `9` families (`demand`, `battery`, `diesel`, `weather`, `generation`, `simbench`, `solar_equipment`, `wind_equipment`, `diesel_equipment`).
  3. **Idempotent Upsert & Duplicate Content Detection**: Tracks `file_size_bytes`, `modified_time`, and `sha256` inside SQLite (`metadata/dataset_registry.db`) and syncs to PostgreSQL `metadata`.
- **Verified Output**: `320` files discovered, `320` unique checksums, `0` duplicate files, `0` unclassified files.

---

### Milestone 2 — Incremental Multi-Format Ingestion (Raw → Bronze)
- **Modules**: `data_platform/ingestion/{base,models,csv_connector,simbench_connector,excel_connector,pdf_connector,runner}.py`, `data_platform/run_ingestion.py`
- **Techniques**:
  1. **Incremental Checkpointing**: Before parsing, looks up `(relative_path, sha256)` in SQLite `ingestion_records`. Identical files are skipped (`processed=0, skipped=320` on repeat runs).
  2. **Lossless Raw Preservation**: Reads all columns as strings (`dtype=str`, `keep_default_na=False`) during Bronze extraction so formatting quirks, leading zeros, and negative sentinels (`-999`) are captured verbatim.
  3. **Format Connectors**:
     - `csv_connector`: Encoding fallback chain (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`), NASA POWER header preamble skip detection (`-END HEADER-`), chunked `100,000`-row streaming PyArrow Parquet writes for `> 25 MB` CSVs (`CHETNA_Power_Plants_daily.csv`).
     - `simbench_connector`: Handles semicolon (`;`) delimited European network & profile CSVs.
     - `excel_connector`: Multi-sheet extraction via `openpyxl`/`xlrd`, emitting one table per sheet (splitting `28` monthly SCADA `.xlsx` + `January 2024- June 2025.xlsx` into multi-sheet Bronze artifacts) plus `regional-generation.xls`.
     - `pdf_connector`: Uses PyMuPDF (`fitz`) to extract Caterpillar `C7.1` (`LEHE1585-03.pdf`) & `3512B` (`LEHE1245-05.pdf`) datasheet page text cleanly into structured Bronze Parquet tables.
  4. **Provenance Sidecars**: Every `.parquet` gets a `.metadata.json` sidecar storing source path, SHA-256, row/column counts, connector name, and ingestion timestamp.
- **Verified Output**: `348` Bronze Parquet tables (`12,496,702` rows, `0` failures).

---

### Milestone 3 — Schema Discovery, DuckDB Profiling & Evolution
- **Modules**: `data_platform/profiling/{schema_discovery,profiler}.py`, `data_platform/run_profiling.py`
- **Techniques**:
  1. **In-Memory DuckDB Analytical Profiling**: Queries Bronze Parquets directly with SQL for exact row counts, exact duplicate row counts (`SELECT COUNT(*) - COUNT(DISTINCT *)` or window hash), per-column null percentages, distinct counts, and `TRY_CAST` numeric distributions.
  2. **Semantic Role & Schema Fingerprinting**: Classifies columns semantically (`timestamp`, `power_kw`, `power_mw`, `soc_pct`, `irradiance`, `identifier`, `geography`) and hashes `(column_name, inferred_type)` order into `schema_fingerprint` to track drift in PostgreSQL `catalog.dataset_schemas`.
  3. **Domain Checks**: Explicitly inspects `-999` sentinel counts in NASA POWER files, battery SoC bounds, and SimBench table referential counts.
- **Verified Output**: `348` profile JSONs (`data/quality_reports/profiles/`), `9` family schemas (`catalog/schemas/*.json`), `133` duplicate rows & `6,471,183` null cells cataloged, `0` schema drift changes.

---

### Milestone 4 — Pandera Data Contracts & Referential Integrity
- **Modules**: `data_platform/contracts/pandera_contracts.py`, `data_platform/validation/validator.py`, `data_platform/run_validation.py`
- **Config**: `config/quality_rules/*.yaml` → Exported contracts in `catalog/contracts/*.json`
- **Techniques**:
  1. **Declarative Pandera Contracts**: Dynamically constructs `pandera.DataFrameSchema` rules from YAML (`required_columns`, `numeric_parseable`, `valid_non_empty_timestamp`, `allowed_ranges`, `non_null`). Uses `dtype=None` to stay compatible with Pandas 3.1 `str` & PyArrow string columns.
  2. **Pre-Clean Issue Surfacing**: Validation runs **before** cleaning so structural/range defects are documented visibly rather than masked.
  3. **SimBench Referential Integrity**: Executes `13` DuckDB anti-joins across SimBench network topology (`Load.node -> Node.id`, `RES.node -> Node.id`, `Storage.node -> Node.id`, `PowerPlant.node -> Node.id`, `Switch.nodeA/nodeB -> Node.id`, `Line.nodeA/nodeB -> Node.id`, `Line.type -> LineType.id UNION DCLineType.id`, `Transformer.nodeHV/nodeLV -> Node.id`, `Transformer.type -> TransformerType.id`, `ExternalNet.node -> Node.id`, `Node.substation -> Substation.id`).
- **Verified Output**: `345 / 348` pre-clean tables passed (`3` real defect tables caught cleanly: `January 2024- June 2025.xlsx::Report` repeated headers/null timestamps, `20190313.csv` mislabeled column `"9"` instead of `"TIME"`, `telangana.csv` `4,381` small negative ERA5 solar radiation values); **`0 / 13` SimBench FK failures**.

---

### Milestone 5 — Reusable 4-Stage Cleaning Engine & Quarantine
- **Modules**: `data_platform/cleaning/{structural,missing_values,deduplication,anomalies,engine}.py`, `data_platform/run_cleaning.py`
- **Config**: `config/cleaning_rules/*.yaml`
- **Techniques**:
  1. **Stage 6 (`structural.py`)**: Trims header/cell whitespace, applies deterministic YAML column renames (e.g., battery `20190313.csv` header `"9"` → `"TIME"`), drops `258` empty `Unnamed: N` Excel padding columns, strips blank rows (`1`) and repeated header rows (`2` in NLDC Report).
  2. **Stage 7 (`missing_values.py`)**: Normalizes sentinel strings (`"-999"`, `"-999.0"`, `"NULL"`, `""`) → `None`/`NaN` (`2,280` values fixed); applies physical clamp rules (`surface_solar_radiation_downwards_min >= -5.0` → `0.0`, fixing `4,381` ERA5 radiation artifacts); routes rows missing essential keys (`timestamp` / `date` / `node`) into **`data/quarantine/`** (`4` rows quarantined in `January_2024-_June_2025__Report_a12146.parquet`) instead of failing or dropping silently.
  3. **Stage 8 (`deduplication.py`)**: Drops `125` exact duplicate rows and tags business-key collisions with `is_business_key_duplicate` without silently discarding distinct multi-unit/multi-source readings.
  4. **Stage 9 (`anomalies.py`)**: Computes IQR bounds (`[Q1 - 3*IQR, Q3 + 3*IQR]`) and physical bounds per domain (`SOC_REAL` `[0,100]`, `T2M` `[-50,65]`°C) — **preserving extreme weather/grid events** with explicit `outlier_flag` & `quality_flag` columns.
  - Note: Files `> 500,000` rows stream in `100,000`-row chunks cleanly (`CHETNA_Power_Plants_daily.csv`).
- **Verified Output**: `348` tables in `data/cleaned/` (`12,496,570` rows accepted, `4` quarantined, `125` exact dups removed, `2,280` sentinels fixed, `4,381` values clamped, `158,921` statistical outliers flagged).

---

### Milestones 6 & 7 — Standardization & Silver Layer
- **Modules**: `data_platform/standardization/normalizer.py`, `data_platform/transformations/silver_builder.py`, `data_platform/run_silver.py`
- **Config**: `config/unit_mappings/units.yaml`, `catalog/dictionaries/geography_and_assets.yaml`
- **Techniques**:
  1. **Unit Conversions**:
     - ERA5 temperatures (`2m_temperature_*`, `2m_dewpoint_temperature_*`, `utci_*`): **Kelvin → °C** (`- 273.15`)
     - ERA5 solar radiation (`surface_solar_radiation_downwards_mean`): **J/m²/day → Wh/m²** (`* 1 / 3600`)
     - ERA5 10m wind vectors `(u10, v10)`: Magnitude $\sqrt{u^2 + v^2}$ (`wind_speed_10m_mean_ms`)
     - India energy units: `MU` (`1 MU = 1,000 MWh`) and `GWh` (`1 GWh = 1,000 MWh`) converted into uniform `*_mwh` columns alongside native units.
  2. **Unified Timestamps & Column Naming**: Standardizes all column names to `snake_case` (preserving canonical SimBench names `pLoad`, `pRES`, `eStore`, `nodeA`, `nodeB` for Pandapower compatibility).
  3. **Consolidation & Deduplication by Domain**: Combines `255` daily BESS logs into one `battery_observations.parquet` (`367,200` rows), merges `28` monthly NLDC SCADA workbooks + `Report` into `nldc_generation_hourly.parquet`, separates `diesel` generation from coal/thermal via `is_diesel_unit` (`CHETNA`), and extracts diesel fuel curves + IEA `3.4 MW` wind curve into `data/silver/equipment/`.
- **Verified Output**: `34` curated Silver Parquet tables (`8,279,242` total rows) + `metadata/silver_lineage.json`.

---

### Milestone 8 — Cross-Dataset Reconciliation Gate
- **Modules**: `data_platform/reconciliation/reconciler.py`, `data_platform/run_reconciliation.py`
- **Techniques**: Runs `12` automated DuckDB cross-checks across domains before any Gold product can publish:
  1. `demand_energy_vs_peak_load_factor`: Verifies `total_energy_mwh <= 24 * peak_mw` (`3,933` days, average LF `0.862`, `0` violations).
  2. `weather_telangana_vs_nasa_hourly`: Cross-correlates ERA5 daily Telangana weather against NASA POWER Hyderabad hourly averages (`temperature r = 0.9545`, `wind speed r = 0.8932`).
  3. `diesel_daily_vs_inventory_annual` & `diesel_fuel_curve_monotonicity`: Verifies `1 MU = 1 GWh` accounting and monotone L/hr fuel consumption vs % load.
  4. `battery_soc_capacity_and_power_balance`: Verifies `0 <= SoC <= 100%` and `ESS_max > 0`.
  5. `simbench_*_profile_mapping` & `simbench_profile_time_alignment`: Verifies 100% foreign-key profile name match for `Load`, `RES`, `PowerPlant`, `Storage` and identical `35,136`-step 15-min timestamp grids.
  6. Flags known multi-source nuances (`demand_state_sum_vs_total`, `nldc_solar_vs_all_ind_solar`) transparently as `uncertain` rather than failing or hiding discrepancies.
- **Verified Output**: `12` checks (`10 passed`, `2 uncertain`, **`0 failed`**).

---

### Milestone 9 — Six Gold Energy Data Products
- **Modules**: `data_platform/transformations/gold_builder.py`, `data_platform/run_gold.py`
- **Outputs (`data/gold/`, `11` Parquet tables, `584,090` rows)**:
  1. **Demand (`demand/`)**: `india_demand_daily.parquet` (`3,933` rows) & `india_demand_hourly.parquet` (`33,432` rows — aggregated cleanly via DuckDB `DATE_TRUNC('hour', timestamp)`).
  2. **Weather (`weather/`)**: `india_weather_hourly.parquet` (`51,696` rows, NASA POWER) & `india_weather_daily.parquet` (`16,554` rows, Telangana ERA5).
  3. **Renewable (`renewable/`)**: `india_renewable_observations_hourly.parquet` (`33,432` measured NLDC rows) kept **strictly distinct** from `india_renewable_modeled_hourly.parquet` (`51,696` weather-derived estimates using IEA `3.4 MW` & `85 kW` turbine curves + PV capacity factor, tagged `modelled_estimate`).
  4. **Battery (`battery/`)**: `battery_operations.parquet` (`367,200` rows with `available_charge_kwh` / `available_discharge_kwh`) & `battery_daily_summary.parquet` (`255` days).
  5. **Diesel (`diesel/`)**: `diesel_fleet_daily.parquet` (`24,729` rows) & `diesel_generator_parameters.parquet` (`4` operating points).
  6. **Grid (`grid/`)**: `simbench_network_summary.parquet` (`1,159` subnets, tagged `SimBench_German_Benchmark`).
- **PostgreSQL Sync**: Publishes `9` operational summaries (`energy.published_operational_summaries`) and `4` equipment catalog entries (`energy.equipment_references`).

---

### Milestone 10 — Feature Engineering & Chronological Model Preparation
- **Modules**: `data_platform/feature_engineering/feature_builder.py`, `data_platform/model_preparation/model_prep.py`, `data_platform/run_features.py`
- **Stage 14 Techniques (`data/features/`, `6` tables, `472,588` rows)**:
  - **Strict Causal Lags & Rolling Windows**: Past-only shifts (`shift(1)` prior to `.rolling()` so row $t$ never leaks into rolling means/stds): daily `lag_1d/7d/14d` & `7d/30d` rolling; hourly `lag_1h/24h/168h` & `24h/168h` rolling.
  - **Cyclic & Meteorological Calendar Features**: `sin_hour`, `cos_hour`, `sin_doy`, `cos_doy`, `is_weekend`, `cooling_degree_c`, `heating_degree_c`, Indian meteorological seasons (`Winter`, `Summer`, `Monsoon`, `PostMonsoon`).
  - **Solar Physics**: NOCT cell temperature $T_{cell} = T_{air} + \frac{45 - 20}{800} \cdot G$, temperature derating $1 - 0.004(T_{cell} - 25)$, inverter efficiency (`0.96`), clearness proxy.
  - **Wind Physics**: $v^2$, $v^3$ aerodynamic power proxies, turbine operating region (`below_cut_in`, `ramp_region`, `rated_region`, `cut_out`).
  - **Battery Degradation**: Causal cumulative cycle-equivalent throughput $\sum |P_{bat}(t-1)|\Delta t / (2 \cdot E_{max})$.
  - **SimBench Grid Features**: `renewable_penetration_ratio`, `power_deficit_mw`, `network_connectivity_ratio`, average line loading & resistance.
- **Stage 15 Techniques (`data/model_ready/`, `5` ML tasks)**:
  - **Zero Leakage Guard**: Drops contemporaneous target-derived columns (e.g., `total_generation_mw`, `renewable_total_mw`, `solar_mw`, `wind_mw`, `quality_flag`, `outlier_flag`) before splitting.
  - **Chronological Splitting (`70% train / 15% val / 15% test`)**: Enforces `train.max(ts) <= val.min(ts)` and `val.max(ts) <= test.min(ts)`.
  - **Train-Only Transform Fitting**: Computes `median` imputation and `(mean, std)` normalization exclusively on `train` rows (`scaler_params.json`, `feature_definitions.json`, `dataset_version.json`).
  - **Automated Baselines (Test Split Results)**:

| Task | Test Rows | Persistence RMSE / Acc | Seasonal Naive RMSE | Ridge Linear Test Result |
| --- | --- | --- | --- | --- |
| `demand_forecasting` | `5,015` | `6,740.90 MW` ($R^2 = 0.9073$) | `8,596.85 MW` | **`4,379.38 MW` ($R^2 = 0.9609$)** |
| `solar_forecasting` | `5,015` | `7,599.79 MW` ($R^2 = 0.8887$) | `5,480.22 MW` | **`3,208.88 MW` ($R^2 = 0.9802$)** |
| `wind_forecasting` | `5,015` | `799.12 MW` ($R^2 = 0.9787$) | `2,552.10 MW` | **`687.22 MW` ($R^2 = 0.9843$)** |
| `renewable_forecasting` | `5,015` | `7,344.63 MW` ($R^2 = 0.8880$) | `6,019.78 MW` | **`3,224.44 MW` ($R^2 = 0.9784$)** |
| `anomaly_detection` | `55,080` | Majority Acc: `0.9993` | — | **Acc: `0.9998`, `F1 = 0.9999`** |

---

### Milestone 11 — Simulation & Common Optimization Input Package
- **Modules**: `data_platform/simulation_preparation/sim_prep.py`, `data_platform/run_simulation_prep.py`
- **Outputs (`data/simulation_ready/`)**:
  1. **`simbench/`**: `11` Pandapower-ready network tables (`105,814` buses, `34,772` lines, `73,589` switches), `bus_asset_mapping.parquet`, `network_limits.json`, `5` asset parameter tables, `4` 15-min profile tables (`35,136` steps), and `baseline_operating_point.json`.
  2. **`india_scenarios/`**: Normalized `24h` demand/renewable representative curves, `30.72 kWh` BESS specs (`90.25%` roundtrip eff.), Caterpillar `C7.1` & `3512B` diesel catalogs, and explicit `modelling_assumptions.json`.
  3. **`scenarios/` & PostgreSQL `gridguard.scenarios`**: `7` scenarios (`baseline_normal`, `solar_collapse`, `wind_failure`, `demand_spike`, `line_outage`, `battery_failure`, `diesel_limitation`).
  4. **`optimization_input/`**: Single shared 7-file JSON contract (`demand.json`, `renewable.json`, `battery.json`, `diesel.json`, `grid_constraints.json`, `scenario.json`, `metadata.json`) consumed identically by **Classical MILP**, **QUBO/QAOA discrete recovery**, and **Pandapower AC power-flow** for fair benchmarking.

---

### Milestone 12 — Unified Orchestration, Observability & Fail-Safe Gating
- **Modules**: `data_platform/orchestration/{pipeline_runner,prefect_flow}.py`, `data_platform/reporting/observability.py`, `data_platform/run_pipeline.py`
- **Techniques**:
  1. **Critical-Stage Fail-Stop Gates**: Any ingestion failure (`files_failed > 0`) or reconciliation failure (`failed > 0`) immediately stops downstream Gold/ML/Simulation publishing, while still generating partial failure observability reports and logging `status="failed"` to PostgreSQL.
  2. **Observability & Lineage**: Produces [pipeline_quality_report.json](file:///d:/GridGuardAi/data/quality_reports/pipeline_quality_report.json), [pipeline_quality_report.md](file:///d:/GridGuardAi/data/quality_reports/pipeline_quality_report.md), and [pipeline_lineage.json](file:///d:/GridGuardAi/metadata/pipeline_lineage.json) tracking freshness, completeness (`0.999989`), contract validity (`345/348`), uniqueness (`125` dups removed), consistency (`10/12` passed, `0` failed), referential integrity (`0` FK errors), and stage timings (`1118.077s` end-to-end).
  3. **Prefect Flow Wrapper**: `@flow` and `@task(retries=1)` DAG defined in `prefect_flow.py` with clean decorator fallback.

---

## 5. PostgreSQL + Alembic Database Architecture

Managed via [docker-compose.yml](file:///d:/GridGuardAi/docker-compose.yml) (`postgres:17`, port `5433`) and [0e299d0294a7_initial_gridguard_schemas_and_tables.py](file:///d:/GridGuardAi/alembic/versions/0e299d0294a7_initial_gridguard_schemas_and_tables.py):

| Schema | Tables | Purpose |
| --- | --- | --- |
| `metadata` | `logical_datasets`, `source_files` | SHA-256 registry, paths, ingestion status |
| `pipeline` | `pipeline_runs`, `task_runs`, `execution_logs` | Run audit history (`21` runs recorded; `11` task runs per `--all`) |
| `quality` | `validation_results`, `duplicate_groups`, `quarantine_summaries`, `profiling_summaries` | Pandera results, profiling metrics, quarantine logs |
| `catalog` | `dataset_schemas`, `column_dictionaries`, `units` | Schema fingerprints, drift status, column metadata |
| `energy` | `published_operational_summaries`, `equipment_references` | `9` Gold KPIs + `4` turbine/diesel specs |
| `gridguard` | `scenarios`, `optimization_results`, `simulation_records` | `7` synced scenarios + storage for future MILP/QAOA/Pandapower runs |

---

## 6. Verification Test Suite (`15 / 15` Passing)

Executed via `.\.venv\Scripts\python.exe -m pytest tests/ -v`:

- `tests/unit/test_milestone1_discovery_registry.py` (`3` tests): Streaming SHA-256, rule classification, idempotency
- `tests/unit/test_milestone2_ingestion.py` (`1` test): CSV/SimBench/Excel/PDF connectors & incremental skip
- `tests/unit/test_milestone3_profiling_schema.py` (`1` test): DuckDB profiling, schema catalog & drift detection
- `tests/schema/test_milestone4_contracts.py` (`2` tests): Pandera contracts & SimBench FK enforcement
- `tests/data_quality/test_milestone5_cleaning.py` (`1` test): Structural, missing/sentinel, dedup, outlier & quarantine rules
- `tests/integration/test_milestone6_7_silver.py` (`1` test): Unit conversion & Silver Parquet consolidation
- `tests/data_quality/test_milestone8_reconciliation.py` (`1` test): Cross-domain checks & broken profile detection
- `tests/integration/test_milestone9_gold.py` (`1` test): Gold domains & India vs SimBench isolation
- `tests/integration/test_milestone10_features_models.py` (`1` test): Feature creation, chronological splits, zero leakage & baselines
- `tests/integration/test_milestone11_simulation.py` (`1` test): SimBench/India packages, scenarios & 7 optimization JSONs
- `tests/end_to_end/test_milestone12_e2e_pipeline.py` (`2` tests): Full raw→simulation `--all` test, SHA-256 source immutability & reconciliation fail-stop gate

---

## 7. Quick Command Cheat Sheet

```powershell
# 1. Start PostgreSQL container & apply migrations
docker compose up -d
.\.venv\Scripts\alembic.exe upgrade head

# 2. Run full 11-stage automated pipeline
.\.venv\Scripts\python.exe -m data_platform.run_pipeline --all

# 3. Resume from a specific stage (e.g., skip ingestion/cleaning)
.\.venv\Scripts\python.exe -m data_platform.run_pipeline --from-stage gold

# 4. Regenerate master quality & lineage report only
.\.venv\Scripts\python.exe -m data_platform.run_pipeline --report-only

# 5. Execute all automated tests
.\.venv\Scripts\python.exe -m pytest tests/ -v
```
