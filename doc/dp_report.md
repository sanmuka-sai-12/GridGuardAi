# GridGuardAI — Complete Repository Structure, Dataset Inventory & Data Pipeline Strategy Report

- **Generated At:** `2026-12-04`
- **Repository:** `d:\GridGuardAi` (Branch: `fix_data_pipeline`)
- **Latest Materialized Version:** `v3.1` (`run_20261130T052824Z_7387ad9c`) alongside `v1` and `v3`
- **Scope:** Complete directory structure (`2,300` repository files across `16` top-level folders, excluding `.git`/`.venv`/`__pycache__`), complete multi-layer data inventory (`320` source files → `348` Bronze/Cleaned tables → `34` Silver → `12` Gold → `6` Features → `5` ML Tasks → Simulation Package), and full 20-stage pipeline architecture & engineering strategies.

---

## Section 1 — Complete Repository & Folder Structure

Excluding runtime environments (`.git/`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `node_modules/`), the repository contains **`2,300` files totaling `4,050,587,360` bytes (~`3.77` GiB)**:
- `926` `.parquet` · `835` `.json` · `291` `.csv` · `91` `.py` · `48` `.md` · `29` `.xlsx` · `21` `.log` · `16` `.yaml` · `10` `.txt` · `8` `.svg` · `3` `.db` · `3` `.css` · `2` `.pdf` · `2` `.html` · `2` `.png` · `2` `.tsx` · `1` `.xls` · `1` `.yml` · `1` `.ini` · `1` `.mako` · `1` `.ts` · `1` `.js`

### 1.1 Visual ASCII Directory Tree (Exact Verified Counts)

```text
d:\GridGuardAi\                              (12 root files + 16 top-level directories)
├── .env, .env.example, .gitattributes, .gitignore, README.md
├── alembic.ini, docker-compose.yml, requirements.txt, requirements-lock.txt (59 locked pkgs)
├── data-report.txt, dataset_headers.csv, dataset_headers.txt
│
├── alembic/                                 (3 files | 16,767 B | PostgreSQL migrations)
│   ├── env.py, script.py.mako
│   └── versions/
│       └── 0e299d0294a7_initial_gridguard_schemas_and_tables.py (14,262 B)
│
├── artifacts/                               (0 files — reserved output directory)
│
├── backend/                                 (3 files | 783 B | API scaffold)
│   └── __init__.py, main.py, requirements.txt
│
├── catalog/                                 (17 files | 1,819,916 B | Data contracts & schemas)
│   ├── contracts/                           (6 JSON Pandera/schema contracts v1.0.0)
│   ├── datasets/                            (0 files — reserved)
│   ├── dictionaries/                        (data_dictionary_v2.csv, geography_and_assets.yaml)
│   ├── schemas/                             (9 JSON discovered/registered schemas)
│   ├── source_metadata/                     (0 files — reserved)
│   └── units/                               (0 files — reserved)
│
├── config/                                  (15 YAML files | 20,735 B | Declarative pipeline rules)
│   ├── pipeline.yaml                        (Main path, DB, logging, & stage settings)
│   ├── cleaning_rules/                      (6 YAMLs: battery, demand, diesel, equipment, simbench, weather)
│   ├── quality_rules/                       (6 YAMLs: battery, demand, diesel, equipment, simbench, weather)
│   ├── schemas/                             (0 files — reserved)
│   ├── sources/dataset_classification.yaml    (17 glob classification rules → 9 families)
│   └── unit_mappings/units.yaml             (Canonical units, conversion factors & column aliases)
│
├── data/                                    (2,045 files | 4,042,515,770 B / ~3.76 GiB)
│   ├── raw/                                 (317 source files | 1,240,695,686 B)
│   │   ├── demand/                          (2 CSVs + 29 Excel NLDC workbooks | 749,564,409 B)
│   │   ├── grid_network/simbench/           (20 semicolon CSVs | 133,679,340 B)
│   │   └── india/                           (266 files | 357,451,937 B)
│   │       ├── battery_reference/           (255 daily CSVs across 11 month folders 02..12)
│   │       ├── diesel_reference/            (2 CHETNA CSVs | 294,259,251 B)
│   │       ├── generation/                  (1 CEA regional-generation.xls | 384,000 B)
│   │       └── weather/                     (telangana.csv + 4 NASA CSVs + 2 PV CSVs + 1 Wind CSV)
│   ├── reference/                           (3 source files | 1,938,794 B)
│   │   └── equipment_specs/diesel/          (CAT_C7.1_fuel_curve.csv, LEHE1245-05.pdf, LEHE1585-03.pdf)
│   ├── bronze/                              (348 Parquets + 348 metadata JSONs = 696 files | 616.56 MB)
│   │   ├── equipment/                       (6 Parquets + 6 JSONs across diesel/solar/wind)
│   │   ├── india/                           (322 Parquets + 322 JSONs across 5 sub-domains)
│   │   └── simbench/                        (20 Parquets + 20 JSONs)
│   ├── cleaned/                             (348 Parquets | 656.24 MB — mirrors bronze hierarchy)
│   ├── quarantine/demand/                   (1 Parquet: January_2024-_June_2025__Report_a12146.parquet)
│   ├── silver/                              (34 Parquets | 394.48 MB — default v1 root)
│   │   ├── equipment/                       (5 Parquets)
│   │   ├── india/                           (9 Parquets across battery/demand/diesel/generation/weather)
│   │   └── simbench/                        (16 grid Parquets + profiles/ 4 Parquets)
│   ├── gold/                                (11 Parquets | 14.81 MB — v1 default Gold root)
│   ├── features/                            (6 Parquets | 32.18 MB — v1 default features)
│   ├── model_ready/                         (5 task dirs × [3 Parquets + 3 JSONs] = 30 files)
│   ├── quality_reports/                     (15 root reports + profiles/ 348 JSONs = 363 files)
│   ├── simulation_ready/                    (43 files | 61.45 MB)
│   │   ├── india_scenarios/                 (assumptions, battery, demand, diesel, renewable — 11 files)
│   │   ├── optimization_input/              (7 optimization JSONs)
│   │   ├── scenarios/                       (scenario_catalog.json — 7 resilience scenarios)
│   │   └── simbench/                        (asset_parameters, baseline_inputs, network, profiles — 24 files)
│   ├── outputs/                             (0 files — runtime export target)
│   └── versions/                            (193 files | 988.32 MB | versioned v3 & v3.1 artifacts)
│       ├── v3/                              (97 files: 68 Parquets, 24 JSONs, 5 MDs | 474.42 MB)
│       └── v3.1/                            (96 files: 68 Parquets, 24 JSONs, 4 MDs | 513.90 MB)
│           ├── silver/ (34 Parquets)        ├── gold/ (12 Parquets across 6 domains)
│           ├── features/ (6 Parquets)       ├── model_ready/ (5 tasks × 6 files = 30)
│           ├── quarantine/ (1 Parquet)      └── quality_reports/ (13 files incl. 9 JSON + 4 MD)
│
├── data_platform/                           (67 Python modules | 12,266 LOC | 554,258 B)
│   ├── Root CLIs & Core: config.py (372), logging_utils.py (126), versioning.py (347),
│   │   run_discovery.py, run_ingestion.py, run_profiling.py, run_validation.py, run_cleaning.py,
│   │   run_silver.py, run_reconciliation.py, run_gold.py, run_features.py, run_simulation_prep.py, run_pipeline.py
│   ├── discovery/ (scanner.py)              ├── registry/ (sqlite_registry.py)
│   ├── ingestion/ (base, models, runner, csv/excel/pdf/simbench connectors)
│   ├── profiling/ (profiler.py, schema_discovery.py)
│   ├── validation/ (validator.py)           ├── contracts/ (pandera_contracts.py, scenario_contract.py)
│   ├── cleaning/ (engine.py, structural.py, missing_values.py, deduplication.py, anomalies.py)
│   ├── standardization/ (normalizer.py, timezone_geo.py)
│   ├── transformations/ (silver_builder.py, gold_builder.py)
│   ├── reconciliation/ (reconciler.py)      ├── feature_engineering/ (feature_builder.py)
│   ├── model_preparation/ (model_prep.py)   ├── simulation_preparation/ (sim_prep.py)
│   ├── orchestration/ (pipeline_runner.py, prefect_flow.py)
│   ├── reporting/ (observability.py, integrity_audit.py, semantic_audit.py, pipeline_audit.py)
│   ├── db/ (models.py, session.py, postgres_sync.py)
│   └── deduplication/, integration/, lineage/, quality/  (0 files — empty placeholders)
│
├── doc/                                     (15 legacy/master documentation & audit files | 567.71 KB)
├── docs/                                    (8 engineering & hardening guides | 29.52 KB)
├── frontend/                                (27 files | 378.61 KB | Vite/React dashboard + dist/)
├── logs/                                    (21 .log files: 11 root + 5 v3 + 5 v3.1)
├── metadata/                                (24 files | 3.16 MB: dataset_registry.db, manifests/, versions/)
├── notebooks/, scripts/                     (0 files — empty placeholders)
├── reports/final_verification/              (23 verification reports: 14 MD + 9 JSON)
└── tests/                                   (20 Python test files | 190,659 B | 86 passed, 1 skipped)
    ├── unit/ (12 files)   ├── integration/ (4 files)   ├── data_quality/ (2 files)
    ├── schema/ (1 file)   └── end_to_end/ (1 file)
```

### 1.2 Directory Purpose & File Count Summary Table

| Top-Level Folder | Subfolders | Total Files | Total Bytes | Primary Responsibility |
| :--- | :--- | ---: | ---: | :--- |
| **`data/`** | `raw`, `reference`, `bronze`, `cleaned`, `quarantine`, `silver`, `gold`, `features`, `model_ready`, `simulation_ready`, `quality_reports`, `versions` | `2,045` | `4,042,515,770` | Full medallion storage (`raw` → `v3`/`v3.1` versioned analytical layers & simulation bundle) |
| **`data_platform/`** | `18` subpackages (`14` active, `4` empty) | `67` | `554,258` | All ETL, quality, standardization, feature engineering, simulation prep, audit & DB sync code (`12,266` lines) |
| **`tests/`** | `unit`, `integration`, `data_quality`, `schema`, `end_to_end` | `20` | `190,659` | Automated verification suite (`86 passed, 1 skipped` live on `2026-12-04`) |
| **`metadata/`** | `manifests`, `versions/v3`, `versions/v3.1` | `24` | `3,156,204` | SQLite file registry (`dataset_registry.db`), lineage JSONs, and frozen SHA-256 manifests (`v1`, `v2`, `v3`, `v3.1`) |
| **`config/`** | `cleaning_rules`, `quality_rules`, `sources`, `unit_mappings` | `15` | `20,735` | Declarative pipeline settings, regex/glob classification, units, and per-family cleaning/validation YAML |
| **`catalog/`** | `contracts`, `dictionaries`, `schemas` (+ 3 empty) | `17` | `1,819,916` | Machine-readable JSON contracts (`v1.0.0`), discovered Parquet schemas, and domain dictionaries |
| **`reports/`** | `final_verification` | `23` | `77,416` | Verification gate outputs (`FINAL_V3_1_VERIFICATION_REPORT.md`, quality/lineage/reconciliation JSONs) |
| **`logs/`** | `versions/v3`, `versions/v3.1` | `21` | `16,903` | Stage-scoped execution logs (`silver`, `reconciliation`, `gold`, `model_ready`, `pipeline`, etc.) |
| **`doc/` & `docs/`** | — | `23` | `597,225` | Master audit reports, column/data reviews (`doc/`), and hardening/migration guides (`docs/`) |
| **`alembic/`** | `versions` | `3` | `16,767` | PostgreSQL 17 DDL migration across `6` schemas (`0e299d0294a7`) |
| **`frontend/` & `backend/`** | `src`, `public`, `dist` | `30` | `379,388` | UI & FastAPI application scaffolding |

---

## Section 2 — Complete Multi-Layer Data Inventory (What Data, Types, Counts & Schemas)

### 2.1 Raw & Reference Source Datasets (`320` Files | `1,242,634,480` B Disk / `1,242,011,688` B LF Registry)

All `320` files (`317` in [data/raw/](file:///d:/GridGuardAi/data/raw) + `3` in [data/reference/](file:///d:/GridGuardAi/data/reference)) map deterministically via `17` rules in [dataset_classification.yaml](file:///d:/GridGuardAi/config/sources/dataset_classification.yaml) into **`9` dataset families**:

| # | Dataset Family | Dataset ID | Format | Files | Registry Size | Raw Paths & Scope | Key Domain Data / Observations |
|---:|---|---|---|---:|---:|---|---|
| **1** | `battery` | `india_battery_reference` | `.csv` | `255` | `48,077,632` B | `data/raw/india/battery_reference/02.February..12.December/*.csv` | `367,200` 1-min rows (`2019-02-13`–`2019-12-22`, `30` gap days); `30.72 kWh` BESS (`PV`, `LOAD`, `P_BAT`, `P_GRID`, `SOC_REAL`, `ESS_MAX`, `DOD(%)`). |
| **2** | `demand` | `india_demand_daily_energy_mu` | `.csv` | `1` | `807,563` B | [corrected_daily_energy_met_MU.csv](file:///d:/GridGuardAi/data/raw/demand/corrected_daily_energy_met_MU.csv) | `3,955` rows (`2013-01-01`–`2024-04-28`), `40` cols (`Date`, `Total` + `38` State/UT/utility cols in MU; `236` missing calendar days, `55` dup dates). |
| **3** | `demand` | `india_demand_daily_peak_mw` | `.csv` | `1` | `1,039,164` B | [corrected_peak_met_MW.csv](file:///d:/GridGuardAi/data/raw/demand/corrected_peak_met_MW.csv) | `3,955` rows (`2013-01-01`–`2024-04-28`), `40` cols (daily peak MW nationwide & by State/UT). |
| **4** | `demand` | `india_nldc_demand_solar_wind` | `.xlsx` | `29` | `747,709,770` B | `data/raw/demand/Electricity Demand, Solar and Wind Generation Data/.../*.xlsx` | `28` monthly SCADA (`Sep 2021–Dec 2023`, `Sheet1`/`Sheet2` + hidden `_osi_config`) + `January 2024- June 2025.xlsx` (`Report`/`Sheet2`/`Sheet3`). |
| **5** | `generation` | `india_cea_regional_generation` | `.xls` | `1` | `384,000` B | [regional-generation.xls](file:///d:/GridGuardAi/data/raw/india/generation/regional-generation.xls) | Sheet `OPM1_2` (`1,504 × 18`), CEA daily report dated `23/11/2026` (monitored capacity MW, program/actual MU, coal stock days, outage MW). |
| **6–9** | `weather` | `india_weather_nasa_*` (`humidity`, `solar`, `temperature`, `wind`) | `.csv` | `4` | `3,721,287` B | `data/raw/india/weather/{humidity,solar,temperature,wind}/*.csv` | NASA POWER hourly at Hyderabad (`17.3617°N, 78.4752°E`, `LST`): `51,696` rows each (`2021-01-01 00:00`–`2026-11-24 23:00`); `-999` sentinels (`2,280` total). |
| **10** | `weather` | `india_weather_telangana_daily` | `.csv` | `1` | `3,728,648` B | [telangana.csv](file:///d:/GridGuardAi/data/raw/india/weather/telangana.csv) | ERA5 daily (`16,554` rows, `1979-01-01`–`2024-04-27`, `22` cols: 10m u/v wind, 2m temp/dewpoint in Kelvin, `ssrd` J/m², cloud cover `[0,1]`, UTCI). |
| **11** | `solar_equipment` | `equipment_solar_pv_cec` | `.csv` | `2` | `6,663,959` B | [CEC Modules.csv](file:///d:/GridGuardAi/data/raw/india/weather/solar/pv_specs/CEC%20Modules.csv), [CEC Inverters.csv](file:///d:/GridGuardAi/data/raw/india/weather/solar/pv_specs/CEC%20Inverters.csv) | `21,679` PV modules (`STC` `17.5–755 W`, `3` empty `Unnamed` cols) & `2,345` PV inverters (`Paco` `190 W–5.00 MW`). |
| **12** | `wind_equipment` | `equipment_wind_iea_curve` | `.csv` | `1` | `2,285` B | [IEA_Reference_3.4MW_130.csv](file:///d:/GridGuardAi/data/raw/india/weather/wind/turbine_specs/IEA_Reference_3.4MW_130.csv) | `50` rows (`3.0–25.0 m/s`, `51.62–3,370.10 kW`, `Cp`, `Thrust [kN]`, `Ct`). |
| **13–14** | `diesel` | `india_chetna_power_plants_daily` & `_inventory` | `.csv` | `2` | `294,259,251` B | `data/raw/india/diesel_reference/*.csv` | Daily (`3,256,455` rows, `2018-04-01`–`2025-10-04`, incl. `24,729` `THER (DG)` rows across `11` DG plants); Inventory (`10,704` rows, `532` plants, `8` FYs). |
| **15–16** | `diesel_equipment` | `equipment_diesel_cat_specs` | `.csv`, `.pdf` | `3` | `1,938,789` B | `data/reference/equipment_specs/diesel/` (`CAT_C7.1_fuel_curve.csv`, `LEHE1245-05.pdf`, `LEHE1585-03.pdf`) | Cat C7.1 fuel curve (`4` rows, `200 ekW`, **60 Hz** US Tier III) + Cat 3512B datasheet (`9` pp, **50 Hz**, Standby `1,400 ekW` / Prime `1,280 ekW`). |
| **17** | `simbench` | `simbench_grid_and_profiles` | `.csv` | `20` | `133,679,340` B | `data/raw/grid_network/simbench/*.csv` | Semicolon German grid topology (`105,814` Nodes, `34,772` Lines, `45,041` Loads, `73,589` Switches across `1,159` subnets, `voltLvl` `1,3,5,7`) + `35,136` 15-min profiles (`2016`). |

### 2.2 Bronze (`348`) & Cleaned (`348`) Layers
- **Bronze ([data/bronze/](file:///d:/GridGuardAi/data/bronze)):** `348` Parquet files + `348` `.metadata.json` sidecars (`616.56 MB`), containing **`12,496,702` raw rows** (Excel multi-sheet files explode into `1` Parquet per visible worksheet; PDFs convert page text into `1` row/page).
- **Cleaned ([data/cleaned/](file:///d:/GridGuardAi/data/cleaned)):** `348` Parquet files (`656.24 MB`), containing **`12,496,570` accepted rows**, with exact accounting: `4` quarantined rows (`missing_essential`), `125` exact duplicates removed, `1` blank row removed, `2` repeated header rows removed (`12,496,570 + 4 + 125 + 1 + 2 = 12,496,702`). Added audit metadata columns on every table: `missing_fields_count`, `quality_flag`, `is_business_key_duplicate`, `outlier_flag`.

### 2.3 Silver Standardized Layer (`v3.1`: `34` Tables | `8,279,242` Rows)

| Silver Subdomain | Tables (`#`) | Table Names & Row Counts (`v3.1`) | Standardizations Applied |
| :--- | :---: | :--- | :--- |
| **`silver/equipment/`** | `5` | `diesel_datasheet_pages` (`12`), `diesel_fuel_curves` (`4`), `pv_inverters` (`2,343`), `pv_modules` (`21,677`), `wind_turbine_power_curves` (`50`) | Lowercase snake-case columns, stripped trailing unnamed columns (`CEC Modules`), preserved PDF text pages. |
| **`silver/india/battery/`** | `1` | `battery_observations` (`367,200`, `26` cols) | Per-file `ESS_MAX` (`30.72 kWh`) forward-fill; `battery_energy_kwh = p_bat/60`; `ess_stored_energy_kwh`, `segment_id`, `gap_flag`, `true_delta_ess_kwh` computed without cross-gap leaks. *(Note: `depth_of_discharge_pct` left un-ffilled.)* |
| **`silver/india/demand/`** | `2` | `daily_demand` (`3,912`, `46` cols), `daily_peak` (`3,912`, `45` cols) | Normalized 38 State/UT/utility headers; derived `total_mwh = total * 1000` (MU → MWh). |
| **`silver/india/diesel/`** | `2` | `diesel_daily_generation` (`3,256,434`, `27` cols), `diesel_plant_inventory` (`10,704`, `46` cols) | Derived `actual_mwh = actual_gwh * 1000`, `is_diesel_unit`, `vendor_flag_raw`, `is_vendor_flagged`, `diesel_quality_status` (`observed_unflagged`/`S`/`PS`/`P`), `data_granularity`. |
| **`silver/india/generation/`** | `2` | `nldc_generation_hourly` (`4,075,224`, `24` cols), `regional_generation_reference` (`1,481`, `15` cols) | Consolidated `29` NLDC workbooks (`Sheet1` + `Report`), mapped `Demand/Solar/Wind/Thermal/Hydro/Gas/Nuclear` + `nighttime_solar_flag` / `nighttime_solar_anomaly_gt50mw`. |
| **`silver/india/weather/`** | `2` | `nasa_weather_hourly` (`51,696`, `10` cols), `telangana_weather_daily` (`16,554`, `41` cols) | Joined 4 NASA files + added `source_tz="LST"`, `ts_utc`, `ts_ist`; converted ERA5 K→°C (`-273.15`), J/m²→Wh/m² (`/3600`), vector wind `sqrt(u²+v²)`. |
| **`silver/simbench/`** | `20` | `16` grid asset tables (`Node` `105,814`, `Switch` `73,589`, `Load` `45,041`, `Coordinates` `37,800`, `Line` `34,772`, `Measurement` `13,878`, `RES` `3,982`, `Storage` `2,718`, etc.) + `4` profile tables (`35,136` steps each) | Normalized `%d.%m.%Y %H:%M` timestamps (`timestamp`), validated all node/profile FKs (`0` failures), isolated from India tables. |

### 2.4 Gold Analytical Layer (`v3.1`: `12` Tables across `6` Domains | `587,932` Rows)

| Domain | Gold Table Path (`v3.1/gold/...`) | Grain / Primary Key (`0` Dup/Null PKs) | Rows | Cols | Key Columns & Verified Quality Notes |
| :--- | :--- | :--- | ---: | ---: | :--- |
| **`demand`** | `demand/india_demand_daily.parquet` | `date` (`1` row/day) | `3,888` | `10` | `total_energy_mu/mwh`, `peak_demand_mw`, `telangana_energy_mu/peak_mw` (`412` nulls), `load_factor` (`44` conflict rows quarantined). |
| **`demand`** | `demand/india_demand_hourly.parquet` | `timestamp_hour` (`1` row/hr) | `33,432` | `12` | `demand_mw`, `wind_mw`, `solar_raw_mw`, `solar_clean_mw`/`solar_mw` (zero-clipped), `solar_quality_flag`, `total_generation_mw`, `source` (`0` nulls). |
| **`demand`** | `demand/telangana_demand_weather_daily.parquet` | `date` (`1` row/day) | `3,887` | `11` | `telangana_energy_mu/peak_mw` (`412` nulls), ERA5 `temp/wind/ssrd/cloud`, spatial scope metadata (`is_proxy_weather`). |
| **`weather`** | `weather/india_weather_hourly.parquet` | `timestamp` (`1` row/hr) | `51,696` | `14` | Hyderabad NASA POWER `temperature_2m_c`, `specific_humidity_g_kg`, `wind_speed_10m_ms` (`72` nulls each), `solar_irradiance_wh_m2` (`2,064` nulls), `ts_utc`/`ts_ist`. |
| **`weather`** | `weather/india_weather_daily.parquet` | `date` (`1` row/day) | `16,554` | `13` | Telangana ERA5 daily weather (`temp_mean_c`, `wind_u/v_mean_ms`, `wind_speed_10m_mean_ms`, `ssrd_mean_wh_m2`, `cloud_cover_mean`; `1–2` nulls). |
| **`renewable`** | `renewable/india_renewable_observations_hourly.parquet` | `timestamp_hour` (`1` row/hr) | `33,432` | `11` | Observed All-India `wind_mw`, `solar_mw`, `solar_raw_mw`, `renewable_total_mw`, `renewable_share_pct` (`12` nulls). |
| **`renewable`** | `renewable/india_renewable_modeled_hourly.parquet` | `timestamp` (`1` row/hr) | `51,696` | `19` | Synthetic modeled `wind_3400kw_modeled_kw`, `wind_85kw_modeled_kw`, `pv_capacity_factor_modeled`, `pv_100kw_modeled_kw` (`data_origin="modeled_estimate"`). |
| **`battery`** | `battery/battery_operations.parquet` | `timestamp` (`1` row/min) | `367,200` | `17` | `pv/load/battery/grid_power_kw`, `state_of_charge_pct`, `ess_max_kwh` (`30.72`), `available_charge/discharge_kwh`, `depth_of_discharge_pct` (**`366,945` nulls**), `true_delta_ess_kwh` (`31` nulls). |
| **`battery`** | `battery/battery_daily_summary.parquet` | `date` (`1` row/observed day) | `255` | `8` | `observations`, `min/max/mean_soc_pct`, `min/max_battery_power_kw`, `ess_max_kwh` (`0` nulls). |
| **`diesel`** | `diesel/diesel_fleet_daily.parquet` | `(date, plant_name, unit)` | `24,729` | `21` | `THER (DG)` daily generation + joined FY `installed_capacity_mw`, vendor flags (`S`/`PS`/`P`), `emissions_tonnes` & `emission_factor_ton_mwh` (**`16,274` nulls**). |
| **`diesel`** | `diesel/diesel_generator_parameters.parquet` | `load_percent` | `4` | `8` | `CAT_C7.1` (`200 kW`, `60 Hz`) load% (`25..100`) vs `fuel_l_per_hour` (`13.8..56.4`). |
| **`grid`** | `grid/simbench_network_summary.parquet` | `(subnet, voltage_level)` | `1,159` | `10` | Per-subnet counts & capacities (`bus_count`, `load_count`, `total_load_mw`, `res_count`, `total_res_mw`, `storage_count`, `total_storage_mwh`, `benchmark_origin`). |

### 2.5 Feature Store (`6` Tables | `472,543` Rows), ML-Ready (`5` Tasks) & Simulation (`v3.1`)

- **Feature Store ([data/versions/v3.1/features/](file:///d:/GridGuardAi/data/versions/v3.1/features)):**
  - `demand_daily_features.parquet`: `3,888` rows × `26` cols (lags `1d/7d/14d`, rolling `7d/30d`, cyclical calendar, `is_peak_demand_day`).
  - `demand_hourly_features.parquet`: `33,432` rows × `42` cols (lags `1h/24h/168h`, causal weather `lag_1h`, `cooling_degree_c`/`heating_degree_c`, `is_morning/evening_peak_hour`).
  - `solar_features.parquet`: `33,432` rows × `39` cols (`irradiance_lag_1h`, `irradiance_rolling_3h`, `pv_cell_temp_c`, `pv_temp_derate_factor`, `inverter_efficiency`, `pv_clearness_proxy`).
  - `wind_features.parquet`: `33,432` rows × `36` cols (`wind_speed_sq/cube`, `wind_speed_lag_1h`, `wind_speed_rolling_6h`, `wind_operating_region`, `wind_lag_1h/24h`).
  - `battery_features.parquet`: `367,200` rows × `42` cols (gap-aware `soc_lag_1`, `load_lag_1`, `pv_lag_1`, `net_load_rolling_12`, `degradation_cycle_equiv`, `is_statistical_anomaly`, `is_confirmed_fault`).
  - `simbench_grid_features.parquet`: `1,159` rows × `19` cols (`renewable_penetration_ratio`, `power_deficit_mw`, `network_connectivity_ratio`).
- **Model-Ready Splits ([data/versions/v3.1/model_ready/](file:///d:/GridGuardAi/data/versions/v3.1/model_ready)):** Each of the `5` tasks stores `train.parquet`, `val.parquet`, `test.parquet`, `feature_definitions.json`, `scaler_params.json` (fit strictly on train), and `dataset_version.json` (`0` nulls in any split):
  - `demand_forecasting` (`23,401 / 5,015 / 5,015`, `21` feats, `provisional`) · `solar_forecasting` (`23,401 / 5,015 / 5,015`, `18` feats, `provisional`) · `wind_forecasting` (`23,401 / 5,015 / 5,015`, `16` feats, `provisional`) · `renewable_forecasting` (`23,401 / 5,015 / 5,015`, `20` feats, `provisional`) · `anomaly_detection` (`257,039 / 55,081 / 55,080`, `30` feats, `has_confirmed_fault_labels=false`).
- **Simulation Package ([data/simulation_ready/](file:///d:/GridGuardAi/data/simulation_ready)):** Strict separation between `india_scenarios/` (profiles & parameters), `simbench/` (`105,814` buses & `35,136` 15-min profiles), `optimization_input/` (`7` solver JSONs), and `scenarios/scenario_catalog.json` (`7` stress scenarios).

---

## Section 3 — Data Pipeline Strategies, Execution Order & Technical Steps

The GridGuardAI platform organizes processing into **20 logical data-engineering stages** orchestrated through **`11` sequential runner steps** (`PIPELINE_STAGES` + `reporting` in [pipeline_runner.py](file:///d:/GridGuardAi/data_platform/orchestration/pipeline_runner.py) and optional Prefect DAG [prefect_flow.py](file:///d:/GridGuardAi/data_platform/orchestration/prefect_flow.py)).

```text
[Raw & Reference] ──► (1-2) Discovery & SQLite Registry ──► (3) Multi-Format Bronze Ingestion
      ──► (4-5) DuckDB Profiling & Pandera Contracts ──► (6-9) 4-Pass Cleaning & Quarantine
      ──► (10 & 12-13) Unit/TZ Standardization & Silver Parquet ──► (11) Cross-Domain Reconciliation [GATE]
      ──► (10 & 13) Gold Analytical Tables (6 Domains) ──► (14) Causal & Gap-Aware Feature Store
      ──► (15) Chronological ML Splits & Train-Only Scaling ──► (16) SimBench + India Simulation Prep
      ──► (17-20) Observability, Integrity/Semantic Audits, Manifest Freezing & PostgreSQL Sync
```

### 3.1 Stage-by-Stage Architecture & Applied Strategies

#### Stages 1–2: Source Discovery, Regex Classification & SQLite Registry
- **Modules:** [run_discovery.py](file:///d:/GridGuardAi/data_platform/run_discovery.py), [scanner.py](file:///d:/GridGuardAi/data_platform/discovery/scanner.py), [sqlite_registry.py](file:///d:/GridGuardAi/data_platform/registry/sqlite_registry.py)
- **Strategies Used:**
  1. **Recursive Streaming Hashing:** Scans `data/raw` and `data/reference` computing SHA-256 checksums without loading multi-hundred-MB files into RAM.
  2. **Priority Glob Rule Engine:** Evaluates `17` rules from [dataset_classification.yaml](file:///d:/GridGuardAi/config/sources/dataset_classification.yaml) using `_compile_glob()` so zero files remain unclassified (`unclassified_count = 0`).
  3. **Soft-Delete Lifecycle (`ING-001/002`):** Retains provenance rows in `dataset_registry.db` while toggling `is_active = 0` for removed files, and inspects `PRAGMA table_info` for backward compatibility with legacy SQLite files.

#### Stage 3: Format-Specific Bronze Ingestion & Incremental Skip
- **Modules:** [runner.py](file:///d:/GridGuardAi/data_platform/ingestion/runner.py), [csv_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/csv_connector.py), [excel_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/excel_connector.py), [pdf_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/pdf_connector.py)
- **Strategies Used:**
  1. **Format Connector Dispatch (`select_connector`):** Handles CSV (with encoding detection, SimBench `;` delimiter, and NASA POWER multi-line metadata header skipping), Excel (`openpyxl` streaming `.xlsx` skipping `veryHidden` `_osi_config` sheets + `xlrd` `.xls`), and PDF (PyMuPDF text extraction per page).
  2. **Incremental Checksum Caching:** Compares live SHA-256 against `source_files` before parsing to avoid redundant Parquet rewrites.
  3. **Atomic Write Guarantee:** Writes Parquet + `.metadata.json` sidecar via staging temp files + `os.replace()` with strict path containment validation.

#### Stages 4–5: DuckDB Profiling & Pandera Schema Contracts
- **Modules:** [profiler.py](file:///d:/GridGuardAi/data_platform/profiling/profiler.py), [schema_discovery.py](file:///d:/GridGuardAi/data_platform/profiling/schema_discovery.py), [validator.py](file:///d:/GridGuardAi/data_platform/validation/validator.py), [pandera_contracts.py](file:///d:/GridGuardAi/data_platform/contracts/pandera_contracts.py)
- **Strategies Used:**
  1. **In-Process SQL Profiling (`DuckDB`):** Summarizes row counts, null counts, data types, and value ranges over all `348` Bronze Parquets without instantiating full Pandas DataFrames (`348` per-table JSON profiles written).
  2. **Chunked Pandera & Referential Checks:** Validates batches in chunks for memory efficiency and enforces foreign-key checks across SimBench `Node` → `Line`/`Transformer`/`Load`/`Switch`/`Coordinates`.

#### Stages 6–9: Config-Driven 4-Pass Cleaning & Non-Destructive Quarantine
- **Modules:** [engine.py](file:///d:/GridGuardAi/data_platform/cleaning/engine.py), [structural.py](file:///d:/GridGuardAi/data_platform/cleaning/structural.py), [missing_values.py](file:///d:/GridGuardAi/data_platform/cleaning/missing_values.py), [deduplication.py](file:///d:/GridGuardAi/data_platform/cleaning/deduplication.py), [anomalies.py](file:///d:/GridGuardAi/data_platform/cleaning/anomalies.py)
- **Strategies Used:**
  1. **Pass 1 — Structural (`structural.py`):** Drops fully empty/unnamed columns (`258` dropped), blank rows (`1`), and repeated mid-file header rows (`2`).
  2. **Pass 2 — Sentinels & Missing (`missing_values.py`):** Converts source sentinel markers (`-999` → `NULL`, `2,280` cells normalized) per [config/cleaning_rules/](file:///d:/GridGuardAi/config/cleaning_rules) without speculative mean imputation; routes rows missing essential keys (`4` rows) to `quarantine/`.
  3. **Pass 3 — Exact vs Business-Key Deduplication (`deduplication.py`):** Removes `125` exact byte-identical rows and preserves `1,554` business-key conflicts with `is_business_key_duplicate=true` for domain-aware conflict resolution later.
  4. **Pass 4 — Clamping & Statistical Outlier Tagging (`anomalies.py`):** Clamps configured out-of-bound values (`4,381` weather irradiance floors) and flags `158,921` statistical IQR outliers via `outlier_flag` without silently discarding observations.

#### Stages 10–13: Standardization, Silver Construction, Cross-Domain Reconciliation Gate & Gold Products
- **Modules:** [normalizer.py](file:///d:/GridGuardAi/data_platform/standardization/normalizer.py), [timezone_geo.py](file:///d:/GridGuardAi/data_platform/standardization/timezone_geo.py), [silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py), [reconciler.py](file:///d:/GridGuardAi/data_platform/reconciliation/reconciler.py), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py)
- **Strategies Used:**
  1. **Unit & Column Normalization ([units.yaml](file:///d:/GridGuardAi/config/unit_mappings/units.yaml)):** Converts MU → MWh (`×1000`), GWh → MWh (`×1000`), Kelvin → °C (`-273.15`), J/m² → Wh/m² (`/3600`), 1-min kW → kWh (`/60`).
  2. **Non-Destructive Telemetry Preservation:** Separates `solar_raw_mw` from zero-clipped `solar_clean_mw` / `solar_mw` and retains `nighttime_solar_flag`; preserves CHETNA `S`/`PS`/`P` vendor indicators as `vendor_flag_raw` + `diesel_quality_status`.
  3. **Strict Time-Gap & Daily Boundary Discipline:** Forward-fills `ESS_MAX` strictly within individual battery CSVs, builds `segment_id` across the `30` multi-day gaps (`dt != 60s`), and blocks `true_delta_ess_kwh` computation across segment boundaries (`31` boundary nulls retained).
  4. **Fail-Stop Reconciliation Gate (`reconciler.py` → `_check_reconciliation`):** Halts Gold publication if any of the `12` cross-dataset checks fails (`demand_energy_vs_peak_load_factor`, `demand_state_sum_vs_total` coverage-aware check across `38` entities, `nldc_solar_vs_all_ind_solar`, `diesel_daily_vs_inventory_annual`, `weather_telangana_vs_nasa_hourly`, `diesel_fuel_curve_monotonicity`, `battery_soc_capacity_and_power_balance`, and `5` SimBench profile alignment checks).

#### Stages 14–15: Causal Feature Engineering & Leak-Free ML Preparation
- **Modules:** [feature_builder.py](file:///d:/GridGuardAi/data_platform/feature_engineering/feature_builder.py), [model_prep.py](file:///d:/GridGuardAi/data_platform/model_preparation/model_prep.py)
- **Strategies Used:**
  1. **Strict Causal Lag Enforcement:** Excludes contemporaneous target proxies (`total_generation_mw`, `solar_mw`, `wind_mw`, subcomponents) via explicit `removed_leakage_columns` and limits weather predictors to causal `lag_1h` / past rolling windows.
  2. **Gap-Aware Lagging (`add_gap_aware_lags`):** Ensures `battery_features` lags (`soc_lag_1`, `load_lag_1`, `pv_lag_1`, `net_load_rolling_12`) never cross day gaps (`0` leaked cross-gap lags verified).
  3. **Chronological Splits & Train-Only Preprocessing:** Splits strictly by timestamp (no random shuffling) into `train`/`val`/`test`, fits `scaler_params.json` on `train` only (`train_only_fit: true`), and logs baseline metrics (Persistence, Seasonal Naive, Ridge, Logistic, RF, XGBoost, LightGBM).

#### Stages 16–20: Simulation Prep, Observability, Deep Audits, Versioning & PostgreSQL Sync
- **Modules:** [sim_prep.py](file:///d:/GridGuardAi/data_platform/simulation_preparation/sim_prep.py), [observability.py](file:///d:/GridGuardAi/data_platform/reporting/observability.py), [integrity_audit.py](file:///d:/GridGuardAi/data_platform/reporting/integrity_audit.py), [semantic_audit.py](file:///d:/GridGuardAi/data_platform/reporting/semantic_audit.py), [versioning.py](file:///d:/GridGuardAi/data_platform/versioning.py), [postgres_sync.py](file:///d:/GridGuardAi/data_platform/db/postgres_sync.py)
- **Strategies Used:**
  1. **German Twin / Indian Operation Isolation (`sim_prep.py`):** Enforces domain boundary in `modelling_assumptions.json` while generating `7` resilience stress scenarios + unified optimization JSON inputs.
  2. **Consolidated Observability Gate (`observability.py`):** Checks stage completion, report freshness, version alignment, SimBench FKs, and PG sync status before setting `data_pipeline_validated=true` and `production_ready=true` (`v3.1` currently sets `false` because Stages 1–5 were skipped in `partial` mode).
  3. **Dual-Hash Immutable Manifests (`versioning.py`):** Records both file `sha256` and canonical Arrow IPC `content_sha256` (excluding volatile `pipeline_run_id`) to guarantee bit-level dataset reproducibility across reruns (`v1 66/66`, `v3 68/68`, `v3.1 68/68`).
  4. **Relational DB Sync (`postgres_sync.py` + Alembic):** Syncs run metadata and summary tables across `6` PostgreSQL schemas (`metadata`, `pipeline`, `bronze`, `silver`, `gold`, `features_sim`) managed via Alembic revision `0e299d0294a7`.

---

### Companion Audit Deliverable
For the security scan, test blind spots, live verification verdicts (`Part 15`), and prioritized remediation plan (`P0–P3` for target `v4`), see [report_data_pipeline.md](file:///d:/GridGuardAi/doc/report_data_pipeline.md).
