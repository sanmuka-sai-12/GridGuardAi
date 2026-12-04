# GridGuardAI — Master Data Collection, Data Engineering & Data Pipeline Audit (`v4` Baseline Assessment)

- **Audit Date (UTC / Local Verified):** `2026-12-04`
- **Repository:** `d:\GridGuardAi` (Git branch: `fix_data_pipeline`)
- **Audit Scope:** Strictly **READ-ONLY** audit covering Parts 1–15 (Source Collection, Discovery/Registry, Bronze, Cleaning, Silver, Reconciliation, Gold, Features/ML-Readiness, Simulation Inputs, PostgreSQL/Alembic DB, Code Architecture, Security/Governance, Testing, and Prioritized P0–P3 Roadmap).
- **Audit Target:** Readiness assessment for **GridGuardAI Data Pipeline v4** baseline (evaluating the latest materialized `v3.1` outputs alongside `v1` and `v3`).
- **Safety Compliance:** Zero modifications were made to `data_platform/`, `config/`, `data/`, `metadata/`, `tests/`, Docker containers, or database schemas during this audit. Only this report file was created.

---

## Report 1 — Executive Summary & Architecture Overview

### 1.1 Platform Scope & Version Landscape
GridGuardAI integrates historical Indian national/state power demand, NLDC SCADA and Report renewable/load telemetry, NASA POWER & ERA5 weather records, battery energy storage system (BESS) 1-minute telemetry, CHETNA daily diesel/thermal/hydro/nuclear generation and plant inventories, equipment specification curves/datasheets (PV, Wind, Caterpillar Diesel), and a German SimBench distribution-grid digital twin (`voltLvl` 1, 3, 5, 7) to supply downstream forecasting, anomaly detection, and resilience simulation modules.

At audit time (`2026-12-04`), the repository holds four version labels with distinct physical states:

| Version | Physical Location | Manifest Status (`versioning.py --verify`) | Role & State Observed at Audit |
| :--- | :--- | :--- | :--- |
| **`v1`** | [v1_manifest.json](file:///d:/GridGuardAi/metadata/versions/v1_manifest.json) + shared Bronze/Cleaned/Silver baseline paths | `passed` (`66/66` matched) | Uncorrected historical baseline (`V1_LABEL`). |
| **`v2`** | [v2_manifest.json](file:///d:/GridGuardAi/metadata/versions/v2_manifest.json), [v2_migration_plan.json](file:///d:/GridGuardAi/metadata/versions/v2_migration_plan.json) | Manifest present; `data/versions/v2/` not materialized locally | Intermediate schema/correction migration plan. |
| **`v3`** | [data/versions/v3/](file:///d:/GridGuardAi/data/versions/v3) & [v3_manifest.json](file:///d:/GridGuardAi/metadata/versions/v3_manifest.json) | `passed` (`68/68` matched) | Hardened baseline (`run_20261130T045722Z_d8ffbf7c`, partial Stages 10–20 rerun over Bronze/Cleaned; historical PG sync `pg_run_id=66..71` reported in `final_pipeline_verification.md`). |
| **`v3.1`** | [data/versions/v3.1/](file:///d:/GridGuardAi/data/versions/v3.1) & [v3.1_manifest.json](file:///d:/GridGuardAi/metadata/versions/v3.1_manifest.json) | `passed` (`68/68` matched) | Latest materialized release (`run_20261130T052824Z_7387ad9c`), built as a partial downstream rerun (`execution_mode: "partial"`). |

### 1.2 Verified Key Numbers (`2026-12-04`)

| Dimension | Verified Count / Metric | Evidence Source |
| :--- | :--- | :--- |
| **Source Files on Disk** | `320` files (`317` `data/raw` + `3` `data/reference`), `1,242,634,480` bytes (~`1.157` GiB); `.csv`: `288`, `.xlsx`: `29`, `.xls`: `1`, `.pdf`: `2` | Disk scan vs [dataset_registry.db](file:///d:/GridGuardAi/metadata/dataset_registry.db) |
| **Zero-Byte / Duplicate Raw Files** | `0` zero-byte files; `0` exact duplicate SHA-256 content pairs across paths | Disk SHA-256 walk |
| **Dataset Families / Classification Rules** | `9` dataset families governed by `17` rules | [dataset_classification.yaml](file:///d:/GridGuardAi/config/sources/dataset_classification.yaml) & [discovery_report.json](file:///d:/GridGuardAi/metadata/discovery_report.json) |
| **Raw Line-Ending Registry Drift** | `266` CSV files on disk show SHA-256 mismatch vs `dataset_registry.db` due to LF→CRLF Git checkout (`\r\n -> \n` restores 100% hash & byte match) | Disk vs SQLite `source_files` + [.gitattributes](file:///d:/GridGuardAi/.gitattributes) |
| **Bronze & Cleaned Layers** | `348` Bronze Parquets (`12,496,702` rows) → `348` Cleaned Parquets (`12,496,570` rows accepted, `4` quarantined, `125` exact duplicates removed, `1` blank row removed, `2` repeated header rows removed) | Direct Parquet inspection |
| **Silver Layer (`v3.1`)** | `34` standardized Parquet tables, `8,279,242` total rows (`0` SimBench FK failures) | [pipeline_quality_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/pipeline_quality_report.json) |
| **Gold Layer (`v3.1`)** | `12` Gold Parquet tables across `6` domains (`587,932` total rows; `12/12` PK uniqueness/non-null checks `passed`; `12/12` reconciliation checks `passed`) | [gold_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/gold_report.json), [integrity_audit.md](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/integrity_audit.md) |
| **Features & ML-Ready (`v3.1`)** | `6` feature tables (`472,543` rows); `5` chronological train/val/test tasks (`0` nulls in prepared splits; `4` forecasting tasks `provisional`; `anomaly_detection` has `has_confirmed_fault_labels=false`) | [features_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/features_report.json), [model_ready_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/model_ready_report.json) |
| **Simulation Package** | `data/simulation_ready/`: `7` scenarios (`scenario_catalog.json`), `optimization_input/`, `india_scenarios/`, `simbench/` (`105,814` nodes, `109,047` edges, `1` connected component) | [scenario_catalog.json](file:///d:/GridGuardAi/data/simulation_ready/scenarios/scenario_catalog.json), [modelling_assumptions.json](file:///d:/GridGuardAi/data/simulation_ready/india_scenarios/assumptions/modelling_assumptions.json) |
| **Platform Codebase** | `67` Python files, `12,266` lines; `59` pinned packages; `1` Alembic revision (`0e299d0294a7`) | [requirements-lock.txt](file:///d:/GridGuardAi/requirements-lock.txt), `alembic/versions/` |
| **Test Suite (`2026-12-04`)** | `pytest tests/`: `86 passed, 1 skipped in 29.44s` (skipped: non-elevated Windows symlink privilege in [test_final_rectification.py](file:///d:/GridGuardAi/tests/unit/test_final_rectification.py#L96)) | Live pytest execution (`2026-12-04`) |
| **Live PostgreSQL 17 (`2026-12-04`)** | **`UNAVAILABLE AT AUDIT TIME`** (Docker Desktop Linux Engine stopped; `localhost:5433` `ConnectionTimeout`) | Live SQLAlchemy probe |

### 1.3 High-Level Findings Summary
1. **`v3.1` Fails Its Own Automated Pipeline Release Gate**: [pipeline_quality_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/pipeline_quality_report.json#L5-L25) explicitly records `"execution_mode": "partial"`, `"data_pipeline_validated": false`, `"production_ready": false`, `"pg_sync_status": "pending"`, `"missing_stages": ["discovery", "ingestion", "profiling", "validation", "cleaning"]`, `"simulation_scenarios": 0`, and missing `"simulation_report"`.
2. **CRLF/LF Checkout Hash Drift Breaks Raw Lineage Integrity**: `266` CSV files on disk differ in SHA-256 checksum from `metadata/dataset_registry.db` (`1,242,634,480` B on disk vs `1,242,011,688` B in registry) because [.gitattributes](file:///d:/GridGuardAi/.gitattributes) lacks `*.csv text eol=lf` / `* -text`. Normalizing `\r\n` back to `\n` reproduces the exact registry hashes.
3. **Battery `depth_of_discharge_pct` Is 99.93% NULL in Gold `v3.1`**: While `ess_max_kwh` was forward-filled (`30.72 kWh` across all `367,200` rows), raw daily battery CSVs also populate `DOD(%)` on row 0 only, leaving `366,945 / 367,200` (`99.93%`) rows NULL in [battery_operations.parquet](file:///d:/GridGuardAi/data/versions/v3.1/gold/battery/battery_operations.parquet) and silently filled/altered when built into the `anomaly_detection` `model_ready` split.
4. **CHETNA Diesel Data Contains Undetected State Corruption & 65.8% Missing Emissions**: Raw [CHETNA_Power_Plants_daily.csv](file:///d:/GridGuardAi/data/raw/india/diesel/CHETNA_Power_Plants_daily.csv) mislabels `9` non-Maharashtra `THER (DG)` plants (`AND NICOBAR DG`, `BELLARY DG`, `BRAMHAPURAM DG`, `KOZHIKODE DG`, `LEIMAKHONG DG`, `LVS POWER DG`, `SAMALPATTI DG`, `SAMAYANALLUR DG`, `YELHANKA (DG)`) as `state = MAHARASHTRA` on `2019-10-29`, `2019-10-30`, and `2019-10-31` (`27` rows across `3` dates), and `diesel_fleet_daily.parquet` leaves `emissions_tonnes` and `emission_factor_ton_mwh` NULL for `16,274 / 24,729` (`65.81%`) rows.
5. **CEA Regional Generation Silver Keeps Header/Subtotal Rows Mixed Into Data**: `regional_generation_reference.parquet` (`1,481` rows, extracted from CEA OPM report dated `23/11/2026`) still retains hierarchy/summary labels (`NORTHERN`, `REGION TOTAL`, `DELHI`, `STATE TOTAL`, `SECTOR:`, `TYPE:`) as station records.
6. **External Source Provenance & Licenses Are Completely Unverified**: Neither `config/`, `catalog/`, `doc/`, nor `README.md` records any external dataset download URLs or licenses (`0` official external URLs found). In addition, `LEHE1585-03.pdf` / `CAT_C7.1_fuel_curve.csv` describes a **60 Hz** US EPA Tier III unit whereas India operates at **50 Hz**, and the 50 Hz Cat 3512B PDF (`LEHE1245-05.pdf`) is ingested only as raw text without structured extraction.

---

## Report 2 — Complete Data Collection & Source Inventory Audit

Following Part 3 rigor, **File Existence**, **Source URL**, **Dataset Identity**, **Verified Contents**, **License / Usage Terms**, and **Scientific / Physical Suitability** are evaluated separately so physical presence on disk is never conflated with provenance or suitability.

### 2.1 Master Source Inventory & Provenance Matrix

| Source Group / Dataset | Path Pattern & File Count | File Existence | Source URL in Repo | Dataset Identity (Verified from Headers/Schema) | Verified Contents Summary | License / Terms | Scientific & Physical Suitability |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Daily Energy Demand** | [corrected_daily_energy_met_MU.csv](file:///d:/GridGuardAi/data/raw/demand/corrected_daily_energy_met_MU.csv) (`1` CSV) | Present (`811,519` B disk / `807,563` B LF registry) | `UNVERIFIED` (none in repo) | All-India + 38 State/UT/utility daily energy met (`MU`, Wide CSV, `40` cols) | `3,955` rows (`2013-01-01` to `2024-04-28`), `236` missing calendar days, `55` dup dates, `423` Telangana nulls; `Total` `[2,218.7, 5,224.3]` MU | `UNVERIFIED` | `SUITABLE_WITH_CAVEATS` (Telangana nulls pre-June 2014 state formation + missing days; 12 conflicting dup dates in Silver) |
| **Daily Peak Demand** | [corrected_peak_met_MW.csv](file:///d:/GridGuardAi/data/raw/demand/corrected_peak_met_MW.csv) (`1` CSV) | Present (`1` CSV) | `UNVERIFIED` | All-India + 38 State/UT/utility daily peak demand met (`MW`, `40` cols) | `3,955` rows (`2013-01-01` to `2024-04-28`), `55` dup dates, `423` Telangana nulls; `Total` `[104,283.35, 249,623.0]` MW | `UNVERIFIED` | `SUITABLE_WITH_CAVEATS` (same date conflicts & Telangana gaps as energy CSV) |
| **NLDC Monthly SCADA Workbooks** | `data/raw/demand/Electricity Demand, Solar and Wind Generation Data/.../*.xlsx` (`28` files: `Sep 2021..Dec 2023`, incl. typo `Novemeber 2023.xlsx`) | Present (`28` `.xlsx`) | `UNVERIFIED` | 1-min NLDC SCADA workbooks (`Sheet1`, `Sheet2`, plus `veryHidden` `_osi_config` metadata sheet) | Demand, Solar (`ALL_IND_SOLAR\|P` / `Solar`), Wind, Hydro, Thermal, Nuclear/Gas (`Sep 2021..Dec 2023`); contains `305,929` negative `ALL_IND_SOLAR\|P` rows & `351,847` >50 MW nighttime rows | `UNVERIFIED` | `SUITABLE_WITH_CAVEATS` (negative nighttime SCADA offsets require zero-clipping + quality flagging; nighttime >50 MW telemetry unexplained) |
| **NLDC Hourly/Sub-hourly Report (2024–2025)** | [January 2024- June 2025.xlsx](file:///d:/GridGuardAi/data/raw/demand/Electricity%20Demand,%20Solar%20and%20Wind%20Generation%20Data/Electricity%20Demand,%20Solar%20and%20Wind%20Generation%20Data/January%202024-%20June%202025.xlsx) (`1` `.xlsx`) | Present (`1` `.xlsx`) | `UNVERIFIED` | NLDC Generation/Demand Report (`Report`, `Sheet2`, `Sheet3`) | `Jan 2024 – Jun 2025`; `4` rows quarantined in `v1` quarantine (`missing_essential`); post-Jan 2024 mean demand `+12.6%` vs pre-2024 SCADA (`194,010` vs `172,257` MW) | `UNVERIFIED` | `SUITABLE_WITH_CAVEATS` (schema/regime boundary at `2024-01-01` requires explicit regime annotation) |
| **CEA Regional Generation Report** | [regional-generation.xls](file:///d:/GridGuardAi/data/raw/india/generation/regional-generation.xls) (`1` `.xls`) | Present (`1` `.xls`) | `UNVERIFIED` | CEA Operation Performance Monitoring (`OPM1_2`, `[1504, 18]`), report date `23/11/2026` | Single-day snapshot (`2026-11-23`) of monitored capacity, program/actual generation, coal stock, outages with 4-row merged headers | `UNVERIFIED` | `PARTIALLY_SUITABLE` (single snapshot; Silver parser fails to separate region/state/sector header/subtotal rows from stations) |
| **NASA POWER Hourly Weather** | `T2M`, `QV2M`, `ALLSKY_SFC_SW_DWN`, `WS10M` (`4` CSVs under `data/raw/india/weather/`) | Present (`4` CSVs) | `UNVERIFIED` (NASA/POWER noted in headers, no request URL saved) | NASA POWER / MERRA-2 & CERES SYN1deg (`0.5° × 0.625°`) at `Lat 17.3617, Lon 78.4752` (Hyderabad), elev `494.59 m`, **`LST`** | `51,696` rows (`2021-01-01 00:00` to `2026-11-24 23:00` LST); `-999` sentinels: `72` each in T2M/QV2M/WS10M, `2,064` in irradiance | `UNVERIFIED` | `SUITABLE_WITH_CAVEATS` (single-city Hyderabad proxy for All-India NLDC [`GEO-01`]; `LST` vs `IST` 30-min skew [`WX-01`]; future-dated up to Nov 2026 relative to repo docs) |
| **Telangana Daily Weather (ERA5)** | [telangana.csv](file:///d:/GridGuardAi/data/raw/india/weather/telangana.csv) (`1` CSV) | Present (`3,745,203` B disk / `3,728,648` B LF registry) | `UNVERIFIED` | ERA5 daily meteorological variables (`22` cols) | `16,554` rows (`1979-01-01` to `2024-04-27`, `0` missing days, `291` nulls); `temp_mean` `[290.45, 310.49] K`; `ssrd` `[94,760.27, 1,172,655.9]`; cloud cover `[0.0, 1.0]` | `UNVERIFIED` | `SUITABLE_WITH_CAVEATS` (state-wide ERA5 average; vector-mean wind speed underestimates scalar mean [`WX-02`]) |
| **CEC PV Modules** | [CEC Modules.csv](file:///d:/GridGuardAi/data/raw/india/weather/solar/pv_specs/CEC%20Modules.csv) (`1` CSV) | Present (`1` CSV) | `UNVERIFIED` | CEC Photovoltaic Module Database (`30` cols, incl. `Unnamed: 27..29`) | `21,679` rows, `STC` `[17.5, 755.0]` W, `97,054` raw null cells | `UNVERIFIED` | `SUITABLE` (reference parameter library only; `3` trailing unnamed cols stripped cleanly in Silver) |
| **CEC PV Inverters** | [CEC Inverters.csv](file:///d:/GridGuardAi/data/raw/india/weather/solar/pv_specs/CEC%20Inverters.csv) (`1` CSV) | Present (`1` CSV) | `UNVERIFIED` | CEC Photovoltaic Inverter Database (`17` cols) | `2,345` rows, `Paco` `[190, 5,004,900]` W, `1,026` raw null cells | `UNVERIFIED` | `SUITABLE` (reference parameter library only) |
| **Wind Turbine Power Curve** | [IEA_Reference_3.4MW_130.csv](file:///d:/GridGuardAi/data/raw/india/weather/wind/turbine_specs/IEA_Reference_3.4MW_130.csv) (`1` CSV) | Present (`1` CSV) | `UNVERIFIED` | IEA 3.4 MW Reference Onshore Wind Turbine (`5` cols) | `50` rows, wind `[3.0, 25.0] m/s`, power `[51.62, 3,370.10] kW` (plus `85 kW` microgrid curve derived in Silver) | `UNVERIFIED` | `SUITABLE` (valid power curve; modeled output is strictly synthetic/site-proxied [`modelling_assumptions.json`]) |
| **Battery Telemetry CSVs** | `data/raw/india/battery_reference/02.February..12.December/*.csv` (`255` CSVs) | Present (`255` CSVs) | `UNVERIFIED` | 1-minute hybrid PV-BESS-Grid-Load microgrid logs (`30.72 kWh` BESS) | `367,200` total rows across `255` observed days (`2019-02-13` to `2019-12-22`, `30` calendar gaps); `ESS_MAX` (`30.72`) and `DOD(%)` populated on row 0 only | `UNVERIFIED` | `PARTIALLY_SUITABLE` (`PV - P_GRID - P_BAT - LOAD = 0` exact; site identity & location unverified [`BAT-01`]; `DOD(%)` un-ffilled in `v3.1`; no confirmed fault labels) |
| **CHETNA Daily Power Plants** | [CHETNA_Power_Plants_daily.csv](file:///d:/GridGuardAi/data/raw/india/diesel/CHETNA_Power_Plants_daily.csv) (`1` CSV, LFS) | Present (`1` CSV) | `UNVERIFIED` | Daily plant-level generation across India (`2018-04-01` to `2025-10-04`) | `3,256,455` total rows (`THERMAL` `2,335,112`, `'THERMAL '` `2,013`, `HYDRO` `617,756`, `THER (GT)` `189,173`, `NUCLEAR` `87,672`, `THER (DG)` `24,729` across `11` plant names) | `UNVERIFIED` | `PARTIALLY_SUITABLE` (`25.17%` of DG rows carry unverified vendor flags `S`/`PS`/`P`; Oct 29–31 2019 mislabels 9 DG plants as `MAHARASHTRA`) |
| **CHETNA Plant Inventory** | [CHETNA_Power_Plants_inventory.csv](file:///d:/GridGuardAi/data/raw/india/diesel/CHETNA_Power_Plants_inventory.csv) (`1` CSV) | Present (`1` CSV) | `UNVERIFIED` | Annual fiscal-year installed capacity & plant registry (`8` FYs) | `10,704` rows (`532` plants total); `90` `THER (DG)` rows across `12` plants (`25..730 MW`, total `10,516` MW-FY entries) | `UNVERIFIED` | `SUITABLE_WITH_CAVEATS` (annual static resolution only [`DSL-01`]) |
| **Caterpillar C7.1 Fuel Curve** | [CAT_C7.1_fuel_curve.csv](file:///d:/GridGuardAi/data/reference/equipment_specs/diesel/CAT_C7.1_fuel_curve.csv) (`1` CSV) | Present (`182` B disk / `177` B registry) | `UNVERIFIED` | Manual CSV extract matching `LEHE1585-03.pdf` (`4` load points) | `4` rows (`25/50/75/100%` of `200 ekW`), fuel `13.8..56.4 L/hr` | `UNVERIFIED` | `PARTIALLY_SUITABLE` (**60 Hz US EPA Tier III spec**, whereas India grid frequency is **50 Hz**) |
| **Caterpillar Spec PDFs** | [LEHE1245-05.pdf](file:///d:/GridGuardAi/data/reference/equipment_specs/diesel/LEHE1245-05.pdf) (`9` pp), [LEHE1585-03.pdf](file:///d:/GridGuardAi/data/reference/equipment_specs/diesel/LEHE1585-03.pdf) (`3` pp) | Present (`2` PDFs) | `UNVERIFIED` | `LEHE1245-05`: Cat 3512B (**50 Hz**, Standby `1400 ekW`, Prime `1280 ekW`); `LEHE1585-03`: Cat C7.1 (**60 Hz**, Standby `200 ekW`) | PDF text ingested to Bronze; `LEHE1245-05` (`3512B 50 Hz`) NOT extracted into structured Gold parameters | `UNVERIFIED` | `LEHE1245-05` `SUITABLE` (50 Hz, unused); `LEHE1585-03` `PARTIALLY_SUITABLE` (60 Hz frequency mismatch) |
| **SimBench Distribution Grid** | `data/raw/grid_network/simbench/*.csv` (`20` semicolon CSVs) | Present (`20` CSVs) | `UNVERIFIED` (SimBench benchmark origin noted, no URL/license file) | German HV/MV/LV benchmark power system (`1,159` subnets, `voltLvl` `1, 3, 5, 7`) | `Node` `105,814`, `Switch` `73,589`, `6` HVDC lines (`dcline 1..6` → `DCLineType`), `Load/RES/PowerPlant/Storage` profiles (`35,136` steps in `2016`) | `UNVERIFIED` | `SUITABLE_FOR_BENCHMARK_ONLY` (German network; strictly isolated from Indian operational data [`GEO-02`]) |

### 2.2 Critical Source Provenance Defect: Git CRLF vs Registry LF Checksum Drift
Comparing the live working tree on `2026-12-04` against `metadata/dataset_registry.db` (`first_discovered_at` / `last_seen_at = 2026-11-27T11:13:38Z`) revealed:
- Registry reports `320` files / `1,242,011,688` bytes; live disk holds `320` files / `1,242,634,480` bytes (`+622,792` bytes).
- Exactly **`266` CSV files** fail SHA-256 comparison against `source_files.sha256` in `dataset_registry.db`:
  - `255` daily CSVs under `data/raw/india/battery_reference/`
  - `2` demand CSVs (`corrected_daily_energy_met_MU.csv`: `811,519` B disk vs `807,563` B registry; `corrected_peak_met_MW.csv`)
  - `6` weather & PV/wind CSVs (`Humidity.csv`, `Temperature.csv`, `Solar_radiation.csv`, `wind.csv`, `telangana.csv`: `3,745,203` B vs `3,728,648` B, `CEC Modules.csv`, `CEC Inverters.csv`, `IEA_Reference_3.4MW_130.csv`)
  - `1` reference CSV (`CAT_C7.1_fuel_curve.csv`: `182` B disk vs `177` B registry)
- Replacing `\r\n` with `\n` in tested files (`CAT_C7.1_fuel_curve.csv`, `corrected_daily_energy_met_MU.csv`, `telangana.csv`) restores **100% identical byte counts and SHA-256 digests** to `dataset_registry.db`.
- **Root Cause:** [.gitattributes](file:///d:/GridGuardAi/.gitattributes) only configures LFS for `CHETNA_Power_Plants_daily.csv` and `nldc_generation_hourly.parquet`, leaving all other `.csv` files subject to Windows Git `core.autocrlf=true`. Any Stage 1–3 incremental rerun (`run_ingestion.py` re-hashing raw files) will needlessly re-ingest `266` files or detect spurious checksum changes.

---

## Report 3 — Source-Level Data Quality & Anomaly Assessment

### 3.1 Row Conservation & Cleaning Accounting (Bronze → Cleaned)
Auditing all `348` Bronze Parquets against all `348` Cleaned Parquets directly on disk confirms exact mathematical row conservation:

| Pipeline Metric | Verified Count | Notes |
| :--- | ---: | :--- |
| **Bronze Total Rows Read** | `12,496,702` | Across `348` Parquet tables (`1` table per sheet/CSV/PDF) |
| **Accepted into Cleaned Layer** | `12,496,570` | `99.9989%` acceptance ratio across `348` Cleaned Parquets |
| **Quarantined (`v1/quarantine`)** | `4` | `January_2024-_June_2025__Report_a12146.parquet` (`missing_essential`) |
| **Exact Duplicates Removed** | `125` | Removed during Stage 8 deduplication |
| **Blank Rows Removed** | `1` | Structural cleanup ([structural.py](file:///d:/GridGuardAi/data_platform/cleaning/structural.py)) |
| **Repeated Header Rows Removed** | `2` | Structural cleanup (`12,496,570 + 4 + 125 + 1 + 2 = 12,496,702` exact) |
| **Renamed / Dropped Unnamed Columns** | `5` renamed / `258` dropped | Strips trailing `Unnamed: 27..29` etc. |
| **Sentinels Normalized (`-999` → NULL)** | `2,280` | Exact match to raw NASA POWER (`72*3 + 2,064 = 2,280`) |
| **Physical Clamps Applied** | `4,381` | Driven by `weather.yaml` minimum bounds (`ssrd` clipping) |
| **Business-Key Duplicates Flagged** | `1,554` | Flagged via `is_business_key_duplicate` without silent deletion |
| **Statistical Outliers Flagged** | `158,921` | Flagged via `outlier_flag` (IQR rule in `anomalies.py`) |

> [!WARNING]
> [metadata/ingestion_report.json](file:///d:/GridGuardAi/metadata/ingestion_report.json) currently shows `run_id: 4`, `files_considered: 320`, `files_processed: 0`, `files_skipped_incremental: 320`, `total_rows_ingested: 0`. An idempotent re-run overwrote the global ingestion report with zero counts instead of preserving the cumulative ingestion run or storing per-run snapshots.

### 3.2 Remaining Gold & Silver Data Quality Defects (`v3.1`)

Direct inspection of all `12` Gold Parquet tables (`587,932` rows) in [data/versions/v3.1/gold/](file:///d:/GridGuardAi/data/versions/v3.1/gold) and Silver outputs shows:

| Layer / Table | Total Rows | Defect / Residual Null Finding | Impact & Cause |
| :--- | ---: | :--- | :--- |
| **`gold/battery/battery_operations.parquet`** | `367,200` | **`depth_of_discharge_pct`: `366,945` NULL (`99.93%`)**; `true_delta_ess_kwh`: `31` NULL | Daily CSVs report `DOD(%)` on row `0` only (`255` files = `255` non-null rows). Stage 10/13 forward-filled `ess_max_kwh` (`0` NULLs) but left `depth_of_discharge_pct` un-filled; `31` NULLs in `true_delta_ess_kwh` represent row `0` + `30` calendar gaps (`0` cross-gap leakage). |
| **`gold/diesel/diesel_fleet_daily.parquet`** | `24,729` | **`emissions_tonnes`: `16,274` NULL (`65.81%`)**, `emission_factor_ton_mwh`: `16,274` NULL (`65.81%`) | Zero-generation / offline days or unmapped emission factors leave `65.8%` of emission cells NULL without an explicit zero-vs-unknown discriminator. |
| **Raw & Gold Diesel State Mapping (`CHETNA_Power_Plants_daily.csv`)** | `24,729` `THER (DG)` | **`9` non-Maharashtra DG plants mislabeled `MAHARASHTRA` on `2019-10-29..31` (`27` rows)**; trailing space `'THERMAL '` (`2,013` rows) | Splits `9` stations across `20` `(state, plant)` pairs in `gold/diesel/diesel_fleet_daily.parquet`; statewide diesel aggregations over `2019-10` falsely credit Maharashtra with plants in Andaman, Karnataka, Kerala, Manipur, Andhra Pradesh, and Tamil Nadu. |
| **`silver/india/generation/regional_generation_reference.parquet`** | `1,481` | **Hierarchy headers & subtotals mixed into station rows** (`NORTHERN / None`, `REGION TOTAL`, `DELHI / None`, `STATE TOTAL`, `SECTOR:`, `TYPE:`) | Multi-row CEA `.xls` hierarchy was parsed flat without filtering subheader/subtotal rows, inflating row count and corrupting naive aggregations. |
| **`gold/demand/india_demand_daily.parquet`** & **`telangana_demand_weather_daily.parquet`** | `3,888` / `3,887` | **`telangana_energy_mu`: `412` NULLs**, **`telangana_peak_mw`: `412` NULLs** (`10.60%`) | Pre-Telangana state formation (`2013-01-01`..mid-2014) plus intermittent unreported days (`423` raw nulls minus quarantined conflict dates); additionally `44` rows (`12` conflicting dates) sit in [gold_demand_daily_conflicts.parquet](file:///d:/GridGuardAi/data/versions/v3.1/quarantine/gold_demand_daily_conflicts.parquet). |
| **`gold/weather/india_weather_hourly.parquet`** & **`india_renewable_modeled_hourly.parquet`** | `51,696` | **`solar_irradiance_wh_m2`: `2,064` NULLs (`3.99%`)**, `T2M/QV2M/WS10M`: `72` NULLs each (`2,280` total NULLs) | NASA `-999` sentinels cleanly converted to NULL in Weather, then `india_renewable_modeled_hourly.parquet` zeroes/fills modeled PV & wind over NULL weather rows without flagging imputed/missing meteorology. |
| **`gold/renewable/india_renewable_observations_hourly.parquet`** | `33,432` | **`renewable_share_pct`: `12` NULLs**; raw NLDC workbooks contain **`351,847` >50 MW nighttime solar telemetry rows** and **`305,929` negative `ALL_IND_SOLAR\|P` rows** | Negative nighttime SCADA offsets (`499` Hourly `Solar`, `305,929` sub-hourly `ALL_IND_SOLAR\|P`) were separated into `solar_raw_mw` vs clipped `solar_mw`; however, the `351,847` >50 MW nighttime solar readings (e.g., 01:00–03:00 IST) remain unverified at raw workbook column/unit level. |

---

## Report 4 — Scientific, Physical, Geographical & Domain Consistency Audit

Every major physical, temporal, and geographic check in [semantic_audit.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/semantic_audit.json) and independent DuckDB queries over `v3.1` artifacts was verified:

1. **Battery Energy & Sign Physics (`BAT-01`, `BAT-02`, `BAT-03`)**:
   - **Algebraic Power Balance:** Using `PV - P_GRID - P_BAT - LOAD = 0` (`grid_sign = -1`, `battery_sign = -1`), direct inspection of `367,200` rows yields `max |PV - P_GRID - P_BAT - LOAD| = 1.78 × 10⁻¹⁴ kW` (`mae = 0.0 kW`).
   - **Capacity Conservation:** Forward-filled `ess_max_kwh` is constant `30.72 kWh` across all `367,200` rows, and `max |available_charge_kwh + available_discharge_kwh - ess_max_kwh| = 3.55 × 10⁻¹⁵ kWh`.
   - **SOC & Energy Identities:** `0` out-of-range SOC rows (`[0.0, 100.0]%`), `max |pbat_kwh - pbat/60| = 1.67 × 10⁻¹⁶`, `max |delta_ess - (soc/100)*ess_max| = 1.07 × 10⁻¹⁴`.
   - **Reconciler Divergence Found:** Despite `semantic_audit.py` proving exact `0.0 kW` residual under `PV - P_GRID - P_BAT - LOAD = 0`, [reconciliation_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/reconciliation_report.json#L98-L109) still evaluates `PV + P_GRID + P_BAT - LOAD` (`grid_sign=+1, bat_sign=+1`) and prints `mean_power_balance_residual_kw: 10.857`, passing only because it does not threshold that residual.
   - **Unverified Source Constraints:** Site identity/location of the `30.72 kWh` BESS remains `unverified`, and algebraic closure could imply one channel (`LOAD` or `P_GRID`) was computed by difference rather than independently metered.

2. **Weather Timezone & Wind-Speed Semantics (`WX-01` WARNING, `WX-02` WARNING)**:
   - NASA POWER raw CSV headers explicitly state **`Dates (month/day/year): 01/01/2021 through 11/24/2026 in LST`** at `78.4752°E` (`LST = UTC+05:00`), whereas Indian NLDC power telemetry is typically **`IST (UTC+05:30)`**. Joining `india_weather_hourly.parquet` onto `india_demand_hourly.parquet` by naive timestamp string creates a **30-minute temporal offset risk** (`WX-01`, severity `medium`).
   - `telangana_weather_daily` computes daily `wind_speed_10m_mean_ms = sqrt(u_mean² + v_mean²)` (`[0.02, 6.98] m/s`, `WX-02`), which is mathematically **vector-mean wind magnitude** and systematically underestimates scalar daily wind speed (`mean(sqrt(u²+v²))`) whenever wind direction shifts during the day.
   - Over `1,213` overlapping daily days (`2021-01-01`..`2024-04-27`), ERA5 Telangana daily vs NASA Hyderabad hourly-aggregated compares strongly on temperature (`r = 0.9545`, `MAE = 1.78°C`) and moderately well on wind (`r = 0.8932`).

3. **Geographic Proxy Mismatch & Transition Boundary (`GEO-01` HIGH WARNING, `DEM-01`)**:
   - **Single-City Weather vs National Grid:** `demand_hourly_features.parquet`, `solar_features.parquet`, and `wind_features.parquet` join All-India NLDC totals (`mean ~172–194 GW`) against single-point Hyderabad weather (`17.36°N, 78.48°E`). Independent cross-check confirms `corr(All-India NLDC wind_mw, Hyderabad 3.4MW modeled wind) = 0.5182` across `33,432` hours — confirming weather explains only partial variance of national wind/solar totals (`GEO-01`, severity `high`).
   - **January 2024 Demand Regime Shift (`DEM-01`):** Comparing pre-2024 monthly SCADA (`Sep 2021–Dec 2023`, `20,448` hrs, mean `172,256.58 MW`, std `22,284.29`) vs post-2024 Report (`Jan 2024–Jun 2025`, `12,984` hrs, mean `194,009.99 MW`, std `20,227.71`) shows a **`+12.6%`** jump (`166,557` MW in Dec 2023 → `180,769` MW in Jan 2024), whose exact mix of organic load growth vs SCADA-to-Report definition shift remains unverified.

4. **Diesel Fleet Quality & Equipment Frequency Mismatch (`DSL-01` MEDIUM WARNING)**:
   - Out of `24,729` daily CHETNA `THER (DG)` rows (`11` distinct plant names, `0` negative values, `0` capacity exceedances), `6,225` rows (`25.17%`) carry vendor flags (`S`: `5,633`, `PS`: `579`, `P`: `13`) whose exact definitions are unverified, while `18,504` rows are unflagged (`observed_unflagged`, higher average generation `0.0820 GWh` vs `0.0374 GWh` for `S` and `0.0` for `P`).
   - **Equipment Frequency Mismatch:** `CAT_C7.1_fuel_curve.csv` (`diesel_generator_parameters.parquet`) models a **60 Hz** US EPA Tier III Caterpillar C7.1 (`200 ekW`), incompatible with India's **50 Hz** nominal grid without derating/frequency adjustment, while the **50 Hz** Caterpillar 3512B (`LEHE1245-05.pdf`, `1,400 ekW` standby / `1,280 ekW` prime) remains unparsed in Bronze.

5. **SimBench Network Physical & Topological Integrity (`GEO-02`)**:
   - All `1,159` subnets across `voltLvl` `1, 3, 5, 7` are cleanly stamped `SimBench_German_Benchmark` and isolated from Indian operational tables.
   - Graph topology verified over full `Node`/`Line`/`Transformer`/`Switch` tables: **`105,814` nodes**, **`109,047` edges**, **`1` single connected component**, **`0` isolated single nodes**, and **`0` missing Foreign Keys** (`6` lines without `LineType` ID map cleanly to `dcline 1..6` in `DCLineType.csv`).

---

## Report 5 — 20-Stage Data Pipeline Architecture & Code Audit

### 5.1 Configuration, Codebase Footprint & Execution Architecture
- **Codebase Size:** `67` Python modules (`12,266` lines) inside `data_platform/`.
- **Dependencies:** [requirements-lock.txt](file:///d:/GridGuardAi/requirements-lock.txt) locks `59` packages (`duckdb==2.0.1`, `pandas==3.1.1`, `pandera==0.36.0`, `pyarrow==26.0.1`, `pymupdf==2.2`, `SQLAlchemy==2.1.9`, `psycopg==3.3.9`, `alembic==1.20.1`, `xlrd==2.0.2`, `openpyxl==3.1.5`).
- **Config Defect Found:** [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml#L43-L57) declares a **duplicate YAML key** `quality_reports_dir` (at line `43` and line `57`), causing silent last-wins override under PyYAML.

### 5.2 Complete 20-Stage Implementation Map

| Stage(s) | Responsibility | Primary Modules (Verified Paths & Line Counts) | Verified Strengths & Concrete Code Findings |
| :--- | :--- | :--- | :--- |
| **1–2** | Discovery & SQLite Registry | [run_discovery.py](file:///d:/GridGuardAi/data_platform/run_discovery.py) (`87`), [scanner.py](file:///d:/GridGuardAi/data_platform/discovery/scanner.py) (`286`), [sqlite_registry.py](file:///d:/GridGuardAi/data_platform/registry/sqlite_registry.py) (`598`) | `_compile_glob` classification across `17` rules (`dataset_classification.yaml`); `ING-001/002` soft-delete (`is_active`) + legacy `PRAGMA table_info` compatibility. Weakened by CRLF drift on `266` CSVs. |
| **3** | Multi-Format Ingestion (Bronze) | [run_ingestion.py](file:///d:/GridGuardAi/data_platform/run_ingestion.py) (`37`), [runner.py](file:///d:/GridGuardAi/data_platform/ingestion/runner.py) (`376`), [csv_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/csv_connector.py) (`305`), [excel_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/excel_connector.py) (`266`), [pdf_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/pdf_connector.py) (`117`) | Atomic writes (`os.replace`) & path containment checks; `excel_connector._stream_xlsx_sheets` skips `_osi_config` (`line 110`). **Gaps:** `ingestion_report.json` overwritten by no-op re-runs; PDF connector has no max page/file size limit. |
| **4–5** | Profiling & Pandera Contracts | [run_profiling.py](file:///d:/GridGuardAi/data_platform/run_profiling.py) (`33`), [profiler.py](file:///d:/GridGuardAi/data_platform/profiling/profiler.py) (`563`), [schema_discovery.py](file:///d:/GridGuardAi/data_platform/profiling/schema_discovery.py) (`173`), [validator.py](file:///d:/GridGuardAi/data_platform/validation/validator.py) (`268`), [pandera_contracts.py](file:///d:/GridGuardAi/data_platform/contracts/pandera_contracts.py) (`243`) | Chunked Parquet validation & SimBench FK checks via DuckDB. **Gap:** Partial pipeline runs skip validation/profiling completely, leaving `validity_contracts_total: 0` in `v3.1/quality_reports/pipeline_quality_report.json`. |
| **6–9** | Structural Cleaning, Sentinels, Dedup & Outliers | [run_cleaning.py](file:///d:/GridGuardAi/data_platform/run_cleaning.py) (`34`), [engine.py](file:///d:/GridGuardAi/data_platform/cleaning/engine.py) (`363`), [structural.py](file:///d:/GridGuardAi/data_platform/cleaning/structural.py) (`100`), [missing_values.py](file:///d:/GridGuardAi/data_platform/cleaning/missing_values.py) (`63`), [deduplication.py](file:///d:/GridGuardAi/data_platform/cleaning/deduplication.py) (`40`), [anomalies.py](file:///d:/GridGuardAi/data_platform/cleaning/anomalies.py) (`79`) | Config-driven YAML rules (`6` cleaning + `6` quality YAMLs) with exact row conservation across `12.496M` rows. **Gap:** Cleaning metadata/flags do not trigger domain-specific row filtering (e.g., CEA `OPM1_2` subheaders) or multi-column daily ffill (`DOD(%)`). |
| **10–13** | Silver, Reconciliation, Gold & Standardization | [silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py) (`704`), [reconciler.py](file:///d:/GridGuardAi/data_platform/reconciliation/reconciler.py) (`483`), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py) (`610`), [normalizer.py](file:///d:/GridGuardAi/data_platform/standardization/normalizer.py) (`143`), [timezone_geo.py](file:///d:/GridGuardAi/data_platform/standardization/timezone_geo.py) (`120`) | Preserves `solar_raw_mw` vs clipped `solar_mw`, `vendor_flag_raw` vs `diesel_quality_status`, `12` Gold PK grains, and `12/12` reconciliation checks. **Defects:** Missing `DOD(%)` ffill; unstripped CEA headers; `CHETNA` Oct-2019 state anomaly unflagged; `reconciler.py` uses wrong battery sign equation (`10.857 kW` residual). |
| **14–15** | Feature Engineering & Model Preparation | [feature_builder.py](file:///d:/GridGuardAi/data_platform/feature_engineering/feature_builder.py) (`550`), [model_prep.py](file:///d:/GridGuardAi/data_platform/model_preparation/model_prep.py) (`511`) | Strict causal weather lags, gap-aware `add_gap_aware_lags` (`0` cross-gap leaks), chronological splits, and explicit `removed_leakage_columns`. **Gaps:** `anomaly_detection` includes 4 constant features & 99.93%-null `depth_of_discharge_pct`; relies on statistical outliers (`has_confirmed_fault_labels=false`). |
| **16–20** | Simulation Prep, Orchestration, Audits, Versioning & DB | [sim_prep.py](file:///d:/GridGuardAi/data_platform/simulation_preparation/sim_prep.py) (`434`), [pipeline_runner.py](file:///d:/GridGuardAi/data_platform/orchestration/pipeline_runner.py) (`277`), [observability.py](file:///d:/GridGuardAi/data_platform/reporting/observability.py) (`294`), [integrity_audit.py](file:///d:/GridGuardAi/data_platform/reporting/integrity_audit.py) (`303`), [semantic_audit.py](file:///d:/GridGuardAi/data_platform/reporting/semantic_audit.py) (`641`), [pipeline_audit.py](file:///d:/GridGuardAi/data_platform/reporting/pipeline_audit.py) (`794`), [versioning.py](file:///d:/GridGuardAi/data_platform/versioning.py) (`347`), [postgres_sync.py](file:///d:/GridGuardAi/data_platform/db/postgres_sync.py) (`427`) | Content-hash manifest excludes `pipeline_run_id` (`v1 66/66`, `v3 68/68`, `v3.1 68/68`). **Defect:** `observability.py` marks `v3.1` `data_pipeline_validated=false`, `production_ready=false`, and misses `simulation_report.json` (`simulation_scenarios: 0`) even though `data/simulation_ready/scenarios/scenario_catalog.json` holds `7` scenarios. |

---

## Report 6 — Cross-Dataset Integration, Reconciliation & Database Audit

### 6.1 Cross-Dataset Reconciliation Audit (`v3.1`)
[reconciliation_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/reconciliation_report.json) reports `12/12 passed`, `0 uncertain`, `0 failed`:

- **`demand_energy_vs_peak_load_factor`:** `3,933` overlap days, `0` implausible load factor (`> 1.0`) days, mean load factor `0.862`.
- **`demand_state_sum_vs_total`:** `3,900` distinct days (`3,912` Silver rows), `38` state/UT columns, mean coverage `93.46%` (`9,724` unreported cells preserved un-imputed), mean relative difference `0.1879%`, `3,896/3,912` within `2%` (`max_abs_diff_mu = 589.5`, `max_rel_diff_pct = 26.57%` flagged).
- **`nldc_solar_vs_all_ind_solar`:** `4,062,240` paired rows (`305,929` negative `ALL_IND_SOLAR|P`, `499` negative `Solar`). After zero-clipping, clipped `MAE = 0.0 MW` (`0` diffs `> 50 MW`), though `351,847` >50 MW nighttime rows remain flagged in raw source workbooks.
- **`diesel_daily_vs_inventory_annual`:** `9` matched `(plant, fiscal_year)` pairs; mean abs diff `1.2367 GWh vs MU`.
- **`weather_telangana_vs_nasa_hourly`:** `1,213` overlap days (`r_temp = 0.9545`, `MAE = 1.78°C`, `r_ws = 0.8932`).
- **`diesel_fuel_curve_monotonicity`:** `4/4` points strictly monotonic (`L/hr` vs `load%`).
- **`battery_soc_capacity_and_power_balance`:** `0` invalid SOC rows, `0` invalid capacity rows (`367,200` checked) — **Note sign-equation bug flagged in Report 4 (`mean_power_balance_residual_kw = 10.857`)**.
- **SimBench Profile Integration (`5` checks):** `0` missing profile columns across `Load` (`94`), `RES` (`41`), `PowerPlant` (`320`), `Storage` (`60`); `35,136` identical 15-min intervals (`2016-01-01 00:00` to `2016-12-31 23:45`).

### 6.2 Registry & PostgreSQL / Alembic Database Audit (`2026-12-04`)
- **SQLite Registry (`metadata/dataset_registry.db`):** Intact (`2,048,000` bytes), tracks all `320` logical/source files, checksums, and ingestion statuses — however, `266` CSV disk hashes diverge from stored LF hashes due to Windows CRLF checkout.
- **PostgreSQL 17 Schema Design & Migrations:** Defined cleanly across `6` PostgreSQL schemas (`metadata`, `pipeline`, `bronze`, `silver`, `gold`, `features_sim`) in [db/models.py](file:///d:/GridGuardAi/data_platform/db/models.py) (`308` lines) with initial Alembic revision [0e299d0294a7_initial_gridguard_schemas_and_tables.py](file:///d:/GridGuardAi/alembic/versions/0e299d0294a7_initial_gridguard_schemas_and_tables.py) (`14,262` bytes) and `docker-compose.yml` mapped to `localhost:5433`.
- **Live PostgreSQL Status at Audit Time (`2026-12-04`):** **`NOT_VERIFIED / UNAVAILABLE`**. Probing `localhost:5433` via SQLAlchemy raised `psycopg.errors.ConnectionTimeout` because Docker Desktop Linux Engine daemon was stopped during the read-only audit. Therefore, `v3.1` DB synchronization cannot be marked verified (`pipeline_quality_report.json` also lists `pg_sync_status: "pending"`).

---

## Report 7 — ML-Readiness, Feature Engineering, Leakage & Anomaly Label Audit

### 7.1 Chronological Splits & Integrity Audit (`v3.1`)
[integrity_audit.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/integrity_audit.json) and independent inspection of [model_ready_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/model_ready_report.json) confirm:

| Task Name | Source Feature Table | Train / Val / Test Rows | Nulls in Splits | Features | Leakage & Label Verification | Readiness Status |
| :--- | :--- | ---: | ---: | ---: | :--- | :--- |
| **`demand_forecasting`** | `demand_hourly_features` (`42` cols) | `23,401 / 5,015 / 5,015` | `0` | `21` | `1h_ahead`, causal weather (`lag_1h`), `total_generation_mw`/`solar_mw`/`wind_mw` removed; Ridge test `R²=0.9568` (`RMSE=4,602.27` vs persistence `6,740.90`) | `provisional` (`WX-01`, `GEO-01`, `DEM-01`) |
| **`solar_forecasting`** | `solar_features` (`39` cols) | `23,401 / 5,015 / 5,015` | `0` | `18` | `1h_ahead`, causal irradiance (`lag_1h`, `rolling_3h`), `renewable_total_mw`/`wind_mw` removed; Ridge test `R²=0.973` (`RMSE=3,745.59` vs seasonal naive `5,480.21`) | `provisional` (`WX-01`, `GEO-01`) |
| **`wind_forecasting`** | `wind_features` (`36` cols) | `23,401 / 5,015 / 5,015` | `0` | `16` | `1h_ahead`, causal wind (`lag_1h`, `rolling_6h`), modeled PV & total RE removed; Ridge test `R²=0.9833` (`RMSE=707.68` vs persistence `799.12`) | `provisional` (`WX-01`, `GEO-01`) |
| **`renewable_forecasting`** | `solar_features` (`39` cols) | `23,401 / 5,015 / 5,015` | `0` | `20` | `1h_ahead`, subcomponents (`solar_mw`, `wind_mw`, lags) removed; Ridge test `R²=0.9727` (`RMSE=3,623.64` vs seasonal naive `6,019.77`) | `provisional` (`WX-01`, `GEO-01`) |
| **`anomaly_detection`** | `battery_features` (`42` cols) | `257,039 / 55,081 / 55,080` | `0` | `30` | `current_step`, `0` cross-gap leaked lags across `30` gaps; **`has_confirmed_fault_labels=false`** (`statistical_outlier_only`); `4` zero-var train constants; `depth_of_discharge_pct` included despite `99.93%` NULLs in Gold! RF `F1=0.6814` (`ROC-AUC=0.9011`) | `validated_candidate` (**HOLD — UNSUITABLE FOR FAULT SUPERVISION**) |

### 7.2 Blocking & Non-Blocking ML Findings
1. **Unverified Fault Ground Truth (`anomaly_detection`):** `target_semantics = "statistical_outlier_only_no_verified_fault_labels"`. Baselines (`RF F1 = 0.6814`, `LightGBM F1 = 0.6776`, `XGBoost F1 = 0.6677`) only learn to approximate univariate statistical outlier thresholds rather than real BESS hardware faults.
2. **Zero-Variance & Corrupted Feature Inclusion (`anomaly_detection`):** `ess_max_kwh`, `charge_efficiency`, `discharge_efficiency`, and `roundtrip_efficiency` have zero variance across the entire training set (`257,039` rows). Worse, `depth_of_discharge_pct` is `99.93%` NULL in Gold (`366,945 / 367,200`) yet reaches `0` nulls in the model-ready split through downstream imputation, feeding an essentially dead column into training.
3. **Unresolved Weather-Demand Offset & Proxy Weakness:** Forecasting splits (`2021-09-01`..`2025-06-24`) remain `provisional` until NASA `LST` vs India `IST` (`WX-01`), single-city Hyderabad weather proxy (`GEO-01`, wind `r = 0.5182`), and Jan 2024 demand definition transition (`DEM-01`) are settled.

---

## Report 8 — Simulation & Optimization Input Audit

### 8.1 Materialized Optimization & SimBench Packages
Under [data/simulation_ready/](file:///d:/GridGuardAi/data/simulation_ready):
- **Separation Guardrail:** [modelling_assumptions.json](file:///d:/GridGuardAi/data/simulation_ready/india_scenarios/assumptions/modelling_assumptions.json) enforces `STRICT: SimBench is a German benchmark power grid; India demand/generation/weather are never merged as a physical Indian distribution bus model`, documents Hyderabad proxy weather, separates `3.4 MW` utility vs `85 kW` microgrid wind curves, and flags `30.72 kWh` BESS scaling requirements.
- **Scenarios:** [scenario_catalog.json](file:///d:/GridGuardAi/data/simulation_ready/scenarios/scenario_catalog.json) defines `7` stress scenarios (`baseline_normal`, `solar_collapse` `-80%`, `wind_failure` `15%`, `demand_spike` `+30%`, `line_outage` `dcline 5`, `battery_failure`, `diesel_limitation` `40% cap`), paired with `optimization_input/*.json` (`battery.json`, `demand.json`, `diesel.json`, `grid_constraints.json`, `metadata.json`, `renewable.json`, `scenario.json`).
- **SimBench Readiness:** Contains `2016` 15-min aligned profiles (`35,136` steps), network asset tables, and `baseline_operating_point.json` covering all `1,159` connected subnets.

### 8.2 Simulation Gaps Found
1. **Report Accounting Disconnect:** `data/versions/v3.1/quality_reports/pipeline_quality_report.json` reports `"simulation_scenarios": 0` and `"simulation_report"` in `missing_reports` because `simulation_ready` writes under unversioned `data/simulation_ready/` rather than the `v3.1` versioned directory expected by `observability.py`.
2. **Diesel & BESS Physical Assumptions:** `optimization_input/diesel.json` builds atop the `200 ekW` **60 Hz** Cat C7.1 fuel curve (`CAT_C7.1_fuel_curve.csv`) rather than a 50 Hz Indian-grid curve (`Cat 3512B` `LEHE1245-05.pdf`), and BESS dispatch requires linear scaling from `30.72 kWh`.

---

## Report 9 — Security, Secrets, Governance, Storage, Performance & Reproducibility Audit

### 9.1 Static Security & Hygiene Scan (`67` Python Files)
| Security Control / Surface | Observed Audit Finding | Risk Level |
| :--- | :--- | :--- |
| **YAML Deserialization (`yaml.load`)** | `0` occurrences across `67` Python files (`yaml.safe_load` used exclusively) | `PASSED` |
| **Hardcoded Passwords / Secrets** | `0` literal secret/password assignments found in `data_platform/` | `PASSED` |
| **Shell Execution (`shell=True` / `os.system`)** | `0` occurrences across `67` Python files | `PASSED` |
| **SQL Query Construction** | PostgreSQL uses SQLAlchemy ORM/Core parameterized bindings; `45` DuckDB f-string queries wrap Parquet paths in `_esc(...)` escaping single quotes | `LOW` (acceptable for internal paths; parameterized identifiers preferred over f-strings) |
| **Path Traversal / Atomic Writes** | `sqlite_registry` & Bronze writers validate path containment and publish via temp files + `os.replace` | `PASSED` |
| **CSV Formula Injection** | No cell sanitization (`=`, `+`, `-`, `@` prefix escaping) if CSV exports are re-enabled downstream | `LOW / WARNING` |
| **PDF Resource Limits** | [pdf_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/pdf_connector.py) (`117` lines) extracts all pages via PyMuPDF without file-size or page-count caps | `LOW / WARNING` |

### 9.2 Governance, Reproducibility & Storage Gaps
- **Reproducibility Broken at Source Tier:** `266` CSV files fail SHA-256 verification against `dataset_registry.db` purely due to missing `.gitattributes` LF rules on Windows.
- **Unmaterialized Version Pointer:** `metadata/versions/v2_manifest.json` has no materialized `data/versions/v2/` directory; `metadata/ingestion_report.json` lacks historical run immutability.
- **Unverified Licensing & Lineage:** External URLs and redistribution/commercial licenses are absent for all `17` source groups (`UNVERIFIED`), preventing open-source or commercial production clearance.
- **Duplicate Config Key:** `quality_reports_dir` appears twice in [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml#L43-L57).

---

## Report 10 — Test Suite & CI/Verification Coverage Audit

### 10.1 Live Execution Result (`2026-12-04`)
Running `.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short -ra` directly in this audit yielded:
- **`86 passed, 1 skipped in 29.44s`**
- **Skipped case:** [tests/unit/test_final_rectification.py:96](file:///d:/GridGuardAi/tests/unit/test_final_rectification.py#L96) (`test_fix3_rejects_symlink_version_directory` — `Symlink creation requires elevated privileges on this Windows host`).
- **Manifest CLI checks (`2026-12-04`):** `v1` `66/66 passed`, `v3` `68/68 passed`, `v3.1` `68/68 passed`.

### 10.2 Specific Coverage Blind Spots Discovered
Even with `86` passing tests (largely synthetic micro-fixtures), the current suite misses every critical issue found in this audit:
1. No test verifies live raw file LF/CRLF stability or detects bulk `source_files` SHA-256 drift against `dataset_registry.db`.
2. No assertion guards against >5% missingness on computed Gold features such as `battery_operations.depth_of_discharge_pct` (`99.93%` NULL).
3. No test strips or asserts absence of CEA hierarchy/subtotal strings (`REGION TOTAL`, `STATE TOTAL`, `NORTHERN`, `SECTOR:`) inside `regional_generation_reference.parquet`.
4. No cross-state/time consistency check catches CHETNA single-plant multi-state swaps (`2019-10-29..31` `MAHARASHTRA` mislabeling).
5. No release-gate test blocks on `pipeline_quality_report.json` returning `data_pipeline_validated=false` or `simulation_report` missing in versioned `v3.1` runs.
6. Live PostgreSQL sync/Alembic round-trip tests are unexercised when Docker Desktop is offline (`UNAVAILABLE` during audit).

---

## Part 15 — Final Readiness Verdicts & Release Gate Decisions

| Platform Area | Formal Decision | Key Evidence & Blocking Rationale |
| :--- | :--- | :--- |
| **1. Data Collection & Provenance** | **PARTIALLY VERIFIED / NOT PRODUCTION-APPROVED** | All `320` source files physically exist (`0` missing, `0` empty), but `0` official external download URLs or licenses are documented (`UNVERIFIED`), `266` CSVs drifted LF→CRLF vs registry, `CAT C7.1` is a 60 Hz US spec vs 50 Hz India, and `Cat 3512B` (`50 Hz`) PDF is unparsed. |
| **2. Bronze & Cleaned Layer** | **CONDITIONALLY ACCEPTABLE** | Exact row conservation verified across `348` Parquets (`12,496,702` → `12,496,570` accepted + `4` quarantined + `125` dups + `3` structural); `v1` manifest `66/66`. Weakened by disk CSV CRLF drift and overwritten zero-count `metadata/ingestion_report.json`. |
| **3. Silver Layer (`v3.1`)** | **CONDITIONALLY ACCEPTABLE WITH KNOWN DEFECTS** | `34` tables (`8,279,242` rows), `0` SimBench FKs, standardized units and vendor flags. Blocked from clean certification by CEA hierarchical headers/subtotals inside `regional_generation_reference.parquet` and missing `DOD(%)` ffill in battery telemetry. |
| **4. Gold Layer (`v3.1`)** | **CONDITIONALLY ACCEPTABLE WITH KNOWN DEFECTS** | `12` tables (`587,932` rows), `12/12` PK integrity passed (`0` dup/null PKs), `12/12` reconciliation passed. Degraded by `99.93%` NULL `depth_of_discharge_pct`, `65.81%` NULL `emissions_tonnes`, `27` Oct-2019 CHETNA state-corrupted rows, `351,847` unverified nighttime >50 MW solar telemetry flags, and wrong `reconciler.py` battery residual equation (`10.857 kW`). |
| **5. Cross-Dataset Integration & Database** | **NOT VERIFIED LIVE / PARTIALLY COMPLETE** | DuckDB/Parquet & SimBench cross-domain joins reconciled cleanly and SQLite registry is intact; **live PostgreSQL 17 (`localhost:5433`) was unreachable during audit (`Docker Desktop stopped`)**, so DB synchronization cannot be signed off. |
| **6. Pipeline Engineering & Observability** | **FAILED RELEASE GATE (`data_pipeline_validated=false`)** | `v3.1` partial execution left Stages 1–5 & `simulation_report` missing (`production_ready=false`, `pg_sync_status="pending"`), [pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml) contains duplicate `quality_reports_dir`, and `v2` directory is absent despite manifest presence. |
| **7. Security, Governance & Reproducibility** | **WARNING / ACTION REQUIRED** | Clean static security scan (`0` secrets, `0` unsafe YAML, `0` `shell=True`), but `266` CSV CRLF drift breaks bit-exact reproducibility on Windows checkouts, licenses are missing, and symlink test skips on non-elevated Windows. |
| **8. Final ML-Ready Data Release (`v3.1`)** | **HOLD — PROTOTYPE FORECASTING ONLY / BLOCK ANOMALY SUPERVISION** | **Forecasting (`demand`, `solar`, `wind`, `renewable`)**: Leakage-free & null-free (`0` nulls), marked `provisional` — usable ONLY for baseline prototyping subject to `WX-01` (30-min LST/IST), `GEO-01` (Hyderabad single-city proxy), and `DEM-01` (Jan-2024 boundary). **Anomaly Detection**: **BLOCKED** for supervised fault detection (`has_confirmed_fault_labels=false`, `4` zero-variance train features, `depth_of_discharge_pct` `99.93%` NULL in Gold). |

---

## P0–P3 Prioritized Improvement Roadmap (No Edits Applied — Awaiting Approval)

### P0 — Immediate Release Blockers (Must Fix Before `v4` Certification)

#### P0-1: Enforce LF Line Endings in `.gitattributes` & Re-verify Source Registry Integrity
- **Problem:** `266` CSV files on Windows checkout drifted from LF to CRLF, breaking SHA-256 identity with `metadata/dataset_registry.db`.
- **Evidence:** Live disk SHA-256 check (`2026-12-04`) showed `266` mismatches; converting `\r\n -> \n` restores `100%` byte/hash equality on tested CSVs (`CAT_C7.1_fuel_curve.csv`, `corrected_daily_energy_met_MU.csv`, `telangana.csv`).
- **Affected Files:** [.gitattributes](file:///d:/GridGuardAi/.gitattributes), [metadata/dataset_registry.db](file:///d:/GridGuardAi/metadata/dataset_registry.db).
- **Why It Matters:** Incremental ingestion (`ING-001`) relies on source SHA-256 identity; git checkout drift triggers false dirty states and non-reproducible manifests.
- **Proposed Solution:** Add `*.csv text eol=lf` (and explicit binary markers) to `.gitattributes`, renormalize working tree CSV line endings, and verify `0/320` SHA-256 mismatches against `dataset_registry.db`.
- **Expected Benefit:** Bit-exact cross-OS source checksum reproducibility across `320/320` files.
- **Risk:** `Low` (only normalizes text CSV line endings back to registered LF).
- **Dependencies:** None (first step before any `v4` pipeline execution).
- **Validation Test:** Add unit/CI test asserting `.gitattributes` specifies `*.csv text eol=lf` and live `scanner.scan_sources` matches `dataset_registry.db` hashes with `0` mismatches.

#### P0-2: Forward-Fill `DOD(%)` Per Daily File & Drop Dead/Constant Features from `anomaly_detection`
- **Problem:** `depth_of_discharge_pct` is `99.93%` (`366,945 / 367,200`) NULL in Gold `battery_operations.parquet`, yet reaches `model_ready` `anomaly_detection` as a `0`-null feature alongside `4` zero-variance constant columns (`ess_max_kwh`, `charge_efficiency`, `discharge_efficiency`, `roundtrip_efficiency`), and `is_anomalous` lacks confirmed fault labels (`has_confirmed_fault_labels=false`).
- **Evidence:** Gold inspection (`v4_part4_8_audit.json`), [model_ready_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/model_ready_report.json#L368-L418).
- **Affected Files:** [silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py), [feature_builder.py](file:///d:/GridGuardAi/data_platform/feature_engineering/feature_builder.py), [model_prep.py](file:///d:/GridGuardAi/data_platform/model_preparation/model_prep.py).
- **Why It Matters:** Training ML models on `99.93%`-imputed columns and constant features wastes capacity and misleads practitioners into thinking real hardware fault detection is supported.
- **Proposed Solution:** Forward-fill `DOD(%)` strictly within each validated daily file (`row 0` only when non-null, matching `ess_max_kwh` rule, or validate `DOD = 100 - SOC` consistency); exclude zero-variance features automatically during `model_prep.py`; rename/gate `anomaly_detection` explicitly as unsupervised/statistical anomaly scoring until labeled fault logs exist.
- **Expected Benefit:** Clean physical DoD signal and honest feature set (`0` dead/constant features).
- **Risk:** `Medium` (requires verifying raw daily `DOD(%)` semantics equals constant daily summary vs instantaneous `100 - SOC`).
- **Dependencies:** Raw CSV inspection of `DOD(%)` rows across multiple battery files.
- **Validation Test:** Assert `< 1%` NULLs in `gold/battery/battery_operations.parquet:depth_of_discharge_pct` and `len(zero_variance_features_in_train) == 0` across all `model_ready` tasks.

#### P0-3: Execute Full End-to-End `v4` Run, Sync Live PostgreSQL & Fix `simulation_report` Versioning
- **Problem:** `v3.1` executed Stages 10–20 only (`execution_mode="partial"`), yielding `data_pipeline_validated=false`, `production_ready=false`, `missing_reports` including `simulation_report`, and live PostgreSQL was offline during audit (`pg_sync_status="pending"`). Also [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml#L43-L57) duplicates `quality_reports_dir`.
- **Evidence:** [pipeline_quality_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/pipeline_quality_report.json), [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml#L43-L57), live SQLAlchemy probe (`ConnectionTimeout`).
- **Affected Files:** [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml), [pipeline_runner.py](file:///d:/GridGuardAi/data_platform/orchestration/pipeline_runner.py), [sim_prep.py](file:///d:/GridGuardAi/data_platform/simulation_preparation/sim_prep.py), [observability.py](file:///d:/GridGuardAi/data_platform/reporting/observability.py), [postgres_sync.py](file:///d:/GridGuardAi/data_platform/db/postgres_sync.py).
- **Why It Matters:** Without a full validated run (`Stages 1–20`), written `simulation_report.json`, and live DB sync, the platform fails its own production readiness gate.
- **Proposed Solution:** Remove duplicate `quality_reports_dir` key in `pipeline.yaml`; ensure `sim_prep.py` writes `simulation_report.json` to the versioned `quality_reports_dir`; start PostgreSQL container (`docker compose up -d`), run `alembic upgrade head`, execute full `v4` run, and verify `pg_sync_status == "synced"`.
- **Expected Benefit:** First fully validated end-to-end version (`data_pipeline_validated=true`, `production_ready=true`).
- **Risk:** `Low–Medium` (manifest freezing must follow full run).
- **Dependencies:** `P0-1` (clean source hashes), Docker Desktop / Postgres 17 running.
- **Validation Test:** Assert `pipeline_quality_report.json["data_pipeline_validated"] is True`, `missing_reports == []`, `simulation_scenarios == 7`, and live PG row counts match Gold/Metadata tables.

---

### P1 — High-Priority Data Quality & Scientific Fixes

#### P1-1: Remediate CHETNA `THER (DG)` Oct-2019 State Mislabeling & Zero/Null Emission Semantics
- **Problem:** On `2019-10-29`, `2019-10-30`, and `2019-10-31`, `9` non-Maharashtra `THER (DG)` plants (`27` rows) are labeled `MAHARASHTRA` in [CHETNA_Power_Plants_daily.csv](file:///d:/GridGuardAi/data/raw/india/diesel/CHETNA_Power_Plants_daily.csv), and `16,274 / 24,729` (`65.81%`) rows in `diesel_fleet_daily.parquet` have NULL `emissions_tonnes` / `emission_factor_ton_mwh`.
- **Evidence:** Direct DuckDB audit query (`chetna_state_anomaly` in audit JSON) & Gold inspection.
- **Affected Files:** [silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py).
- **Why It Matters:** State-level diesel generation summaries and emissions inventories are corrupted during Oct 2019 and missing for ~2/3 of records.
- **Proposed Solution:** Cross-validate each plant's daily `state` against its canonical state in `CHETNA_Power_Plants_inventory.csv` / modal historical state, quarantine or deterministically correct & flag (`state_corrected_flag=true`) the `27` anomalous `2019-10` rows, and distinguish `zero_generation_zero_emissions` (`0.0`) from `missing_emission_factor` (`NULL`) in `diesel_fleet_daily.parquet`.
- **Expected Benefit:** Each of the `11` daily `THER (DG)` plants maps `1:1` to its true Indian state (`11` pairs instead of `20`), and emissions completeness is unambiguous.
- **Risk:** `Low`.
- **Dependencies:** None.
- **Validation Test:** Assert `COUNT(DISTINCT (plant_name, state)) == COUNT(DISTINCT plant_name)` (`11`) in `diesel_fleet_daily.parquet`.

#### P1-2: Parse & Strip CEA Hierarchical Subheaders/Totals in `regional_generation_reference.parquet`
- **Problem:** `regional_generation_reference.parquet` (`1,481` rows from `regional-generation.xls`) mixes region headers (`NORTHERN`), `REGION TOTAL`, state headers (`DELHI`), `STATE TOTAL`, `SECTOR:`, and `TYPE:` lines into flat station records.
- **Evidence:** Silver `regional_generation_reference.parquet` sample inspection (`2026-12-04`).
- **Affected Files:** [silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py).
- **Why It Matters:** Any regional sum or station count query over `regional_generation_reference` double-counts totals and treats label rows as power stations.
- **Proposed Solution:** Forward-fill `region`, `state`, `sector`, and `fuel_type` statefully during CEA OPM sheet parsing, drop pure section headers, and separate `REGION TOTAL` / `STATE TOTAL` into verification totals vs pure station rows.
- **Expected Benefit:** Clean relational schema with `region`, `state`, `sector`, `fuel_type`, and `station_name` per row.
- **Risk:** `Low`.
- **Dependencies:** Inspect full 1,504 rows of `regional-generation.xls` header structure.
- **Validation Test:** Assert zero rows with `station_name` matching `^(REGION TOTAL|STATE TOTAL|SECTOR:|TYPE:|SUB-TOTAL)` and compare sum of station capacities against reported `REGION TOTAL`.

#### P1-3: Fix `reconciler.py` Battery Balance Sign Convention & Root-Cause NLDC Nighttime Solar Telemetry
- **Problem:** (a) [reconciler.py](file:///d:/GridGuardAi/data_platform/reconciliation/reconciler.py) checks an inconsistent sign convention for `battery_soc_capacity_and_power_balance` (`mean_power_balance_residual_kw = 10.857`) whereas `semantic_audit.py` proves `PV - P_GRID - P_BAT - LOAD = 0` (`0.0 kW` residual). (b) `351,847` >50 MW nighttime solar readings in raw NLDC workbooks require column/unit verification at Excel row level.
- **Evidence:** [reconciliation_report.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/reconciliation_report.json#L58-L106) vs [semantic_audit.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/semantic_audit.json#L12-L20).
- **Affected Files:** [reconciler.py](file:///d:/GridGuardAi/data_platform/reconciliation/reconciler.py), [excel_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/excel_connector.py), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py).
- **Why It Matters:** Contradictory residuals between `reconciler.py` and `semantic_audit.py` undermine physical audit credibility; unexplained nighttime solar MW telemetry risks training bias in `solar_forecasting`.
- **Proposed Solution:** Align `reconciler.py` to `PV - P_GRID - P_BAT - LOAD` with an explicit strict threshold (`max_mae < 1e-6 kW`), and audit a sample of the `351,847` nighttime solar rows in Excel (e.g., `December 2021.xlsx`, `June 2023.xlsx`, `January 2024- June 2025.xlsx`) to determine whether header misalignment, total-RE mixing, or SCADA fault caused nighttime positive MW, then quarantine/flag accordingly.
- **Expected Benefit:** Zero contradiction across audit reports and physically vetted solar observations.
- **Risk:** `Medium` (if NLDC column mapping changed across workbooks).
- **Dependencies:** Targeted Excel cell inspection before editing `gold_builder.py`.
- **Validation Test:** Assert `battery_soc_capacity_and_power_balance` `mean_power_balance_residual_kw < 1e-6` and zero unexplained nighttime solar MW > threshold without explicit quality flag.

#### P1-4: Preserve Historical `ingestion_report.json` Snapshots & Document `v2` Non-Materialization
- **Problem:** Re-running idempotent ingestion overwrote `metadata/ingestion_report.json` with `0` files/rows ingested, and `v2_manifest.json` lacks a local data directory.
- **Evidence:** [metadata/ingestion_report.json](file:///d:/GridGuardAi/metadata/ingestion_report.json), `metadata/versions/` directory listing.
- **Affected Files:** [runner.py](file:///d:/GridGuardAi/data_platform/ingestion/runner.py), [observability.py](file:///d:/GridGuardAi/data_platform/reporting/observability.py), [versioning.py](file:///d:/GridGuardAi/data_platform/versioning.py).
- **Why It Matters:** Global summary overwrite causes `pipeline_quality_report.json` on partial/idempotent runs to look empty (`0` rows).
- **Proposed Solution:** Archive run-scoped ingestion reports (`ingestion_report_<run_id>.json`) and retain cumulative active-registry counts alongside delta counts; mark `v2` as archived/superseded in manifest index if intentionally pruned.
- **Expected Benefit:** Accurate observability metrics across both incremental and partial runs.
- **Risk:** `Low`.
- **Dependencies:** None.
- **Validation Test:** Run two consecutive ingestions and assert historical first-run metrics remain retrievable and `observability.py` reflects active catalog counts.

---

### P2 — Scientific, Domain & Equipment Alignment

#### P2-1: Resolve Weather Timezone Offset (`WX-01`) & Scalar Wind Semantics (`WX-02`)
- **Problem:** NASA POWER `LST` (`UTC+05:00`) is joined naively onto Indian NLDC demand (presumed `IST` `UTC+05:30`), leaving a potential 30-min skew, while ERA5 Telangana daily wind uses vector magnitude (`sqrt(u_mean² + v_mean²)`).
- **Evidence:** NASA CSV headers (`LST`, `78.4752E`), [semantic_audit.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/semantic_audit.json#L141-L195).
- **Affected Files:** [timezone_geo.py](file:///d:/GridGuardAi/data_platform/standardization/timezone_geo.py), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py), [feature_builder.py](file:///d:/GridGuardAi/data_platform/feature_engineering/feature_builder.py).
- **Why It Matters:** A 30-minute solar irradiance shift directly affects morning/evening ramp error in `solar_forecasting`.
- **Proposed Solution:** Verify NLDC raw workbook solar noon peak alignment vs NASA solar peak (`ALLSKY_SFC_SW_DWN`) empirically to confirm exact NLDC timezone (`IST` vs `UTC+5:30`), then normalize both series to explicit UTC / `IST` timestamps before interpolation/joining; explicitly rename or annotate vector-mean ERA5 wind column.
- **Expected Benefit:** Sub-hourly temporal synchronization between solar generation and irradiance.
- **Risk:** `Medium` (requires empirical solar-noon verification so we don't double-shift).
- **Dependencies:** Read-only solar-noon phase check across NLDC vs NASA POWER.
- **Validation Test:** Cross-correlation lag check between `solar_irradiance_wh_m2` and `solar_mw` peaks at `lag = 0h` (`IST`-aligned).

#### P2-2: Extract 50 Hz Caterpillar 3512B Specs (`LEHE1245-05.pdf`) & Address 60 Hz `C7.1` Mismatch
- **Problem:** Current diesel parameters (`diesel_generator_parameters.parquet`) only reflect the `200 ekW` **60 Hz** US Tier III Cat C7.1 (`CAT_C7.1_fuel_curve.csv`), while `LEHE1245-05.pdf` (`1,400 ekW` **50 Hz** Cat 3512B) is unextracted.
- **Evidence:** PyMuPDF audit (`v4_part3_audit.json`), `gold/diesel/diesel_generator_parameters.parquet`.
- **Affected Files:** [silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py), [sim_prep.py](file:///d:/GridGuardAi/data_platform/simulation_preparation/sim_prep.py).
- **Why It Matters:** India grids run at **50 Hz**; optimization sizing using 60 Hz US specs introduces rating & fuel-consumption error.
- **Proposed Solution:** Add a `frequency_hz` column (`50` vs `60`) to `diesel_generator_parameters.parquet`, extract Cat `3512B` (`50 Hz`, Standby `1,400 ekW` / Prime `1,280 ekW`) structured parameters from `LEHE1245-05.pdf`, and obtain/mark 50 Hz equivalent C7.1 curves if used in India scenarios.
- **Expected Benefit:** Physically frequency-consistent diesel parameters for 50 Hz Indian microgrid optimization.
- **Risk:** `Low`.
- **Dependencies:** User confirmation on preferred 50 Hz generator models for simulation.
- **Validation Test:** Assert `frequency_hz` is non-null in `diesel_generator_parameters.parquet` and India scenarios filter on `50 Hz` or explicitly log scaling caveat.

---

### P3 — Governance, Security Hardening & Test Expansion

#### P3-1: Document Official Source URLs & Licenses in Source Catalog Metadata
- **Problem:** Zero external download URLs or dataset licenses exist in `catalog/`, `config/`, or `doc/`.
- **Evidence:** Repository-wide URL scan (`v4_part3_audit.json`).
- **Affected Files:** [config/sources/dataset_classification.yaml](file:///d:/GridGuardAi/config/sources/dataset_classification.yaml) or a new `catalog/provenance/source_provenance.yaml`.
- **Why It Matters:** Auditability, citation integrity, and legal compliance for commercial or academic distribution.
- **Proposed Solution:** Record verified source portals (e.g., POSOCO/Grid-India NLDC, CEA OPM, NASA POWER API parameters, Copernicus ERA5, SimBench, CEC, IEA Wind, Caterpillar spec sheet IDs) and exact license terms after user verification — never fabricate.
- **Expected Benefit:** `100%` end-to-end provenance & licensing traceability.
- **Risk:** `None`.
- **Dependencies:** User-provided authoritative source links/licenses.
- **Validation Test:** Schema check confirming every `dataset_family` has non-empty `source_url` and `license` fields.

#### P3-2: Security Hardening & Regression Tests for All Newly Found Blind Spots
- **Problem:** Test suite (`86 passed, 1 skipped`) misses CRLF drift, `DOD(%)` 99.93% null, CEA hierarchy subheaders, CHETNA Oct-2019 state swaps, PDF size caps, CSV formula sanitization, and live DB sync CI coverage.
- **Evidence:** Live pytest (`2026-12-04`) & static scan (`v4_part9_13_audit.json`).
- **Affected Files:** [pdf_connector.py](file:///d:/GridGuardAi/data_platform/ingestion/pdf_connector.py), `tests/unit/`, `tests/integration/`.
- **Why It Matters:** Prevents silent regression back to `v3.1` defects when preparing `v4`.
- **Proposed Solution:** Add configurable max PDF size/page limits in `pdf_connector.py`, add formula-injection sanitizer helper for any CSV export path, configure Windows developer mode / fallback symlink mock cleanly, and add regression tests for P0/P1 invariants.
- **Expected Benefit:** Closed test blind spots and stronger operational guardrails before ML training begins.
- **Risk:** `Low`.
- **Dependencies:** Fixes P0–P1 applied first.
- **Validation Test:** Full `pytest tests/` passes cleanly (`>= 92 passed, 0 failed`) alongside live PostgreSQL integration test job.
