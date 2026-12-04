# GridGuardAI — Consolidated Supplementary Data Pipeline Audit (`rr.md`)

- **Audit Date:** `2026-12-04` (`d:\GridGuardAi`, branch `fix_data_pipeline`)
- **Audit Mode:** Strictly **READ-ONLY** verification (`v3.1` latest materialized artifacts alongside `v1` and `v3`).
- **Distinction Framework Applied Throughout:**
  - **Implemented:** Code or pipeline logic exists in `data_platform/`.
  - **Verified:** Empirical query, runtime run, schema profile, or unit test demonstrates the behavior works on actual project data/paths.
  - **Approved:** Satisfies engineering, scientific, governance, and reproducibility acceptance criteria for production release.
- **Companion Structured CSVs (`doc/supplementary_audit/`):**
  - [source_inventory.csv](file:///d:/GridGuardAi/doc/supplementary_audit/source_inventory.csv) (`15` dataset groups covering `320` files across `9` families)
  - [stage_inventory.csv](file:///d:/GridGuardAi/doc/supplementary_audit/stage_inventory.csv) (`20` pipeline stages mapped to `12` milestones)
  - [column_level_quality.csv](file:///d:/GridGuardAi/doc/supplementary_audit/column_level_quality.csv) (`469` columns across `12` Gold + `13` Silver tables)
  - [silver_gold_inventory.csv](file:///d:/GridGuardAi/doc/supplementary_audit/silver_gold_inventory.csv) (`46` tables: `34` Silver + `12` Gold)
  - [defect_register.csv](file:///d:/GridGuardAi/doc/supplementary_audit/defect_register.csv) (`16` tracked defects `DEF-001`..`DEF-016`)

---

## Executive Summary of Newly Verified Findings

Running direct SQL/PyArrow/AST inspections over the live repository (`2026-12-04`) established **seven previously unreported or under-quantified facts**:
1. **Battery vs Hourly Demand Has ZERO Temporal Overlap (`DEF-010`):** `battery_operations.parquet` covers `2019-02-13`–`2019-12-22`, whereas `india_demand_hourly.parquet` covers `2021-09-01`–`2025-06-24` (`0` overlapping hours; `251/255` daily overlap with `india_demand_daily.parquet`). Any joint dispatch experiment using 2019 BESS + post-2021 hourly demand is synthetic scaling, not time-synchronized telemetry.
2. **Diesel Daily vs Inventory `unit` Key Mismatch (`DEF-006`):** Silver `diesel_daily_generation.parquet` stores `unit = "0.0"` (float string), while `diesel_plant_inventory.parquet` stores `unit = "0"`. Joining strictly on `(fiscal_year, plant_name, unit)` matches **`0 / 24,729` rows**, whereas joining on `(fiscal_year, plant_name)` matches **`24,729 / 24,729` (`100%`)** with `0` row multiplication. Furthermore, `0` duplicate PKs exist among the `24,729` `THER (DG)` rows (`777` dup PK groups in `diesel_daily_generation` occur purely in non-DG thermal/hydro rows).
3. **Jan 2024 NLDC Generation Freeze & Source Label Mismatch (`DEF-011`):** In `india_demand_hourly.parquet`, `total_generation_mw` repeats the constant `154,645.48 MW` across multiple hours on `2024-01-29` (`max |gen - demand| = 66,482.51 MW`), yet the `source` column still labels post-Jan 2024 Report rows `"nldc_scada_hourly_agg"`.
4. **SimBench Profiles Have 4 DST Duplicate Local Timestamps (`DEF-014`):** All `4` `SimBench` time-series profile tables (`35,136` steps) contain **`4` duplicate local timestamps** on the European autumn DST clock-fallback hour: `30.10.2016 02:00`, `02:15`, `02:30`, `02:45` (`2` occurrences each).
5. **Exact Duplicate Alias Columns in Gold (`DEF-015`):** `solar_clean_mw` and `solar_mw` are byte-identical (`0` differing rows) across all `33,432` rows of both `india_demand_hourly.parquet` and `india_renewable_observations_hourly.parquet`.
6. **PostgreSQL ORM Scope (`17` Tables, `6` Schemas) Verified Statically; Live Sync `BLOCKED` (`DEF-005`):** [db/models.py](file:///d:/GridGuardAi/data_platform/db/models.py) defines **`17` tables** across `6` schemas (`metadata`, `pipeline`, `quality`, `catalog`, `energy`, `gridguard`) matching Alembic `0e299d0294a7`, NOT Parquet mirror tables. Live `localhost:5433` connection timed out (`Docker Desktop stopped`).
7. **AST Code Health Is Clean With `4` Empty Placeholder Packages (`67` modules, `274` functions):** `0` circular imports, `0` bare `except:`, `0` hardcoded `C:\`/`D:\`/`/home/` paths, `0` `TODO`/`FIXME` comments, `2 / 274` untyped function returns, `4` empty placeholder packages (`deduplication`, `integration`, `lineage`, `quality`), `1` unreferenced optional DAG ([prefect_flow.py](file:///d:/GridGuardAi/data_platform/orchestration/prefect_flow.py)), and `1` duplicate YAML key (`quality_reports_dir` in [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml#L43-L57)).

---

## Report 1 — Complete Source Inventory (`320` Files Across `9` Source Families)

Full structured CSV deliverable: [source_inventory.csv](file:///d:/GridGuardAi/doc/supplementary_audit/source_inventory.csv).

### 1.1 Exact List of All `9` Source Families (`dataset_classification.yaml`)
1. **`demand`** (`31` files: `2` CSV + `29` `.xlsx` | `749,556,497` B registry / `749,564,409` B disk)
2. **`generation`** (`1` `.xls` | `384,000` B)
3. **`weather`** (`5` CSVs: `4` NASA POWER + `1` ERA5 `telangana.csv` | `7,449,935` B registry / `7,673,276` B disk)
4. **`solar_equipment`** (`2` CSVs: CEC Modules & Inverters | `6,663,959` B registry / `6,687,985` B disk)
5. **`wind_equipment`** (`1` CSV: IEA 3.4MW Reference Turbine | `2,285` B registry / `2,336` B disk)
6. **`battery`** (`255` daily CSVs across `02.February..12.December 2019` | `48,077,632` B registry / `48,445,087` B disk)
7. **`diesel`** (`2` CSVs: CHETNA Daily & Inventory | `294,259,251` B both)
8. **`diesel_equipment`** (`3` files: `CAT_C7.1_fuel_curve.csv` + `LEHE1245-05.pdf` + `LEHE1585-03.pdf` | `1,938,789` B registry / `1,938,794` B disk)
9. **`simbench`** (`20` semicolon CSVs | `133,679,340` B both)

### 1.2 Provenance, Redundancy & Missing-Data Gaps
- **External URLs & Licenses:** `UNVERIFIED` across all `17` rules (`0` official download URLs or license files exist in repository metadata/config).
- **Redundancy Assessment:**
  - `CAT_C7.1_fuel_curve.csv` (`4` rows) is a manual CSV extract duplicating the performance table inside `LEHE1585-03.pdf` (`60 Hz`). Not harmful, but leaves `LEHE1245-05.pdf` (`50 Hz` Cat 3512B) unextracted.
  - `CEC Modules.csv` (`21,679` rows) and `CEC Inverters.csv` (`2,345` rows) are reference catalogs only; neither is consumed in `Gold`, `Features`, `Model-Ready`, or `Simulation-Ready`.
  - No bit-exact duplicate raw files exist (`0` matching SHA-256 pairs across paths).
- **Missing Datasets Identified:**
  1. Time-synchronized `2021–2025` Indian utility-scale BESS telemetry (current BESS is `2019` `30.72 kWh` lab/microgrid with `0` hourly overlap with NLDC `2021–2025`).
  2. Multi-region Indian weather stations (`GEO-01`: single Hyderabad point proxies entire national grid).
  3. Confirmed BESS hardware fault logs (`has_confirmed_fault_labels=false`).
  4. `50 Hz` CAT diesel fuel-consumption curve aligned with Indian grid frequency.

---

## Report 2 — Pipeline Architecture (`20` Stages & `12` Milestones)

Full execution CSV: [stage_inventory.csv](file:///d:/GridGuardAi/doc/supplementary_audit/stage_inventory.csv).

### 2.1 Execution Dependency Graph (`pipeline_runner.py` + Offline Phases)

```text
M1: [S1 Discovery] ──► [S2 SQLite Registry]
                             │
                             ▼
M2: [S3 Multi-Format Bronze Ingestion (CSV/XLSX/XLS/PDF)] ──(Gate: files_failed==0)
                             │
             ┌───────────────┴───────────────┐
             ▼                               ▼
M3: [S4 DuckDB Profiling]          M4: [S5 Pandera + SimBench FK Validation]
             └───────────────┬───────────────┘
                             ▼
M5: [S6 Structural] ──► [S7 Missing/Quarantine] ──► [S8 Exact/BK Dedup] ──► [S9 Bounds/Outliers]
                             │
                             ▼
M6-7: [S10 Silver Standardized Builders] ◄── [S12 normalizer & timezone_geo]
                             │
                             ▼
M8: [S11 Cross-Dataset Reconciliation Gate (12 checks)] ──(Fail-Stop: failed==0)
                             │
                             ▼
M9: [S13 Gold Analytical Products (12 tables, 6 domains)]
             │                               │
             ▼                               ▼
M10: [S14 Feature Store (6 tables)]    M11: [S16 Simulation & Opt Prep (7 scenarios + SimBench)]
             │
             ▼
     [S15 Chronological ML Prep (5 tasks)]
             │
             ▼
M12: [S17 Observability & Master Reports]
             │
     ┌───────┼───────────────┐
     ▼       ▼               ▼
[S18 Integrity & Semantic] [S19 Manifest Versioning] [S20 PostgreSQL 17 Sync & Alembic]
```

### 2.2 Complete `12`-Milestone Mapping
1. **M1 (`run_milestone1`):** Source discovery & SQLite registry (`Stages 1–2`) — Executed `v1`, skipped in `v3.1`.
2. **M2 (`run_milestone2`):** Incremental Bronze Parquet + metadata sidecars (`Stage 3`) — Executed `v1`, skipped in `v3.1`.
3. **M3 (`run_milestone3`):** Schema discovery & DuckDB profiling (`Stage 4`) — Executed `v1`, skipped in `v3.1`.
4. **M4 (`run_milestone4`):** Pandera contracts & SimBench FK checks (`Stage 5`) — Executed `v1`, skipped in `v3.1`.
5. **M5 (`run_milestone5`):** 4-pass cleaning & quarantine (`Stages 6–9`) — Executed `v1`, reused in `v3.1`.
6. **M6 (`run_milestone6_7`):** Unit/time/geo standardization (`Stage 12`) — Executed `v3.1`.
7. **M7 (`run_milestone6_7`):** Domain Silver Parquet construction (`Stage 10`) — Executed `v3.1`.
8. **M8 (`run_milestone8`):** 12-check cross-dataset reconciliation gate (`Stage 11`) — Executed `v3.1`.
9. **M9 (`run_milestone9`):** 12 Gold analytical tables (`Stage 13`) — Executed `v3.1`.
10. **M10 (`run_milestone10`):** Feature engineering & chronological ML prep (`Stages 14–15`) — Executed `v3.1`.
11. **M11 (`run_milestone11`):** SimBench & India simulation/optimization package (`Stage 16`) — Executed `v3.1` (report path unaligned).
12. **M12 (`run_full_pipeline` / `generate_master_reports`):** End-to-end orchestration, observability & PG sync (`Stages 17, 20`, extended by Phase 4 `Stages 18–19`).

### 2.3 Order & Redundancy Critique
- **No logical execution inversion exists** in full runs (`M1 -> M12`).
- **Partial-Run Defect:** When `run_full_pipeline(dataset_version="v3.1")` runs `V2_SUPPORTED_STAGES` (`silver` onward), Stages `1–5` (M1–M4) and `6–9` (M5) are bypassed and `observability.py` fails `data_pipeline_validated`. Furthermore, `prefect_flow.py` is an unreferenced duplicate entry point.

---

## Report 3 — Column-Level Data Audit (`12` Gold Tables & Major Silver Tables)

Full `469`-column telemetry (`dtype`, `unit`, `null_count`, `null_pct`, `unique_count`, `min`, `max`, `is_constant`, `is_duplicate_col`, `origin`, `suitability`) is in [column_level_quality.csv](file:///d:/GridGuardAi/doc/supplementary_audit/column_level_quality.csv).

### 3.1 Key Problematic Columns Identified Directly (`v3.1` DuckDB Profile)

| Table | Column | Type | Nulls / % | Unique | Min..Max | Status & Root Cause |
| :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| `gold/battery/battery_operations` | `depth_of_discharge_pct` | `DOUBLE` | `366,945` (`99.93%`) | `64` | `0.00..97.69` | Raw CSVs write `DOD(%)` on row 0 only; Silver ffilled `ess_max_kwh` only → **UNSUITABLE in Gold; silently imputed to 0 nulls in `anomaly_detection`**. |
| `gold/battery/battery_operations` | `ess_max_kwh` | `DOUBLE` | `0` (`0.0%`) | `1` | `30.72..30.72` | Forward-filled constant (`is_constant=True`) — included in `anomaly_detection` as zero-var feature. |
| `gold/battery/battery_operations` | `true_delta_ess_kwh` | `DOUBLE` | `31` (`0.008%`) | `337,108` | `-0.8358..0.8581` | Derived diff within `segment_id`; `31` nulls = row 0 + `30` calendar gaps (correct non-leakage behavior). |
| `gold/diesel/diesel_fleet_daily` | `emissions_tonnes` | `DOUBLE` | `16,274` (`65.81%`) | `461` | `0.0..0.902` | Raw CHETNA sparse/offline days; zero generation not separated from unmapped factor. |
| `gold/diesel/diesel_fleet_daily` | `emission_factor_ton_mwh` | `DOUBLE` | `16,274` (`65.81%`) | `9` | `0.7855..1.522` | Derived from joined CHETNA inventory; `65.81%` NULL. |
| `gold/diesel/diesel_fleet_daily` | `unit` | `VARCHAR` | `0` (`0.0%`) | `1` | `'0.0'..'0.0'` | Constant float string `'0.0'` (mismatches `'0'` in inventory). |
| `gold/demand/india_demand_hourly` | `solar_clean_mw` & `solar_mw` | `DOUBLE` | `0` (`0.0%`) | `27,201` | `0.0..59,899.49` | **Duplicate Columns (`0` differing rows out of `33,432`)** across both hourly Demand & RE Obs Gold. |
| `gold/demand/india_demand_daily` | `telangana_energy_mu`, `telangana_peak_mw` | `DOUBLE` | `412` (`10.60%`) | `3,109` / `2,818` | `47.55..320.0` / `2,711..15,623` | Legitimate pre-2014 state formation + reporting gaps. |
| `gold/weather/india_weather_hourly` | `solar_irradiance_wh_m2` | `DOUBLE` | `2,064` (`3.99%`) | `11,226` | `0.0..1,054.72` | Normalized from NASA `-999` sentinels (`T2M`/`QV2M`/`WS10M` have `72` nulls = `0.14%`). |
| `gold/renewable/india_renewable_modeled_hourly` | `pv_100kw_modeled_kw`, `wind_3400kw_modeled_kw` | `DOUBLE` | **`0` (`0.0%`)** | `11,227` / `1,353` | `0.0..95.44` / `0.0..3,370.10` | **Silently turns `2,064` irradiance & `72` wind NULLs into `0.0` modeled power** without null preservation! |
| `gold/diesel/diesel_generator_parameters` | `generator_model` | `VARCHAR` | `0` | `1` | `'Caterpillar C7.1'` | Single `60 Hz` constant model (`4` load points); `50 Hz` Cat 3512B absent. |
| **Constant Metadata Columns across Gold** | `dataset_version`, `benchmark_origin`, `weather_spatial_scope`, `location`, `weather_source`, `data_origin` | `VARCHAR` / `BOOLEAN` | `0` | `1` each | `'v3.1'`, `'SimBench_German_Benchmark'`, etc. | Intentional constant provenance metadata (must never be fed as ML features). |

---

## Report 4 — Complete Cleaning & Transformation Code Audit

Audited across [structural.py](file:///d:/GridGuardAi/data_platform/cleaning/structural.py), [missing_values.py](file:///d:/GridGuardAi/data_platform/cleaning/missing_values.py), [deduplication.py](file:///d:/GridGuardAi/data_platform/cleaning/deduplication.py), [anomalies.py](file:///d:/GridGuardAi/data_platform/cleaning/anomalies.py), [engine.py](file:///d:/GridGuardAi/data_platform/cleaning/engine.py), [normalizer.py](file:///d:/GridGuardAi/data_platform/standardization/normalizer.py), `timezone_geo.py`, `silver_builder.py`, `gold_builder.py`.

| Transformation | Code Location | Implemented | Mathematically Correct? | Source Appropriate? | Raw Preserved? | Test Reference | Leakage Risk | Correction Needed? |
| :--- | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- |
| **Structural Cleaning** | `structural.py` lines 11–100 | **Yes** | Yes (drops 100%-null `Unnamed` cols, blank rows, repeated header `col0 == col_name`) | Partially (fails on multi-row CEA hierarchy headers/subtotals) | **Yes** (Bronze untouched) | `test_milestone5_cleaning.py` | None | **Yes** (`OPM1_2` CEA parser needed in Silver) |
| **Type Conversion** | `engine.py` lines 186–189; `normalizer.py` | **Yes** | Mostly; CHETNA `unit` stayed `'0.0'` float-string in daily vs `'0'` in inventory | Partial (`unit` coercion mismatch) | **Yes** | `test_milestone6_7_silver.py` | None | **Yes** (normalize diesel `unit` strings) |
| **Date Parsing** | `normalizer.py` `parse_excel_serial_or_datetime` lines 51–72 | **Yes** | Yes (`origin="1899-12-30"`, `dayfirst` auto-detected on row 0 matching `^\d{2}[.-]\d{2}[.-]\d{4}`) | Risky if mixed formats follow row 0 inside one column | **Yes** | `test_milestone6_7_silver.py` | None | Minor (`per-value` vs `iloc[0]` format check) |
| **Timezone Conversion** | `timezone_geo.py`; `silver_builder.py` | **Yes** | Explicit `ts_utc`/`ts_ist` added to NASA weather, **but** hourly demand join uses naive timestamp (`WX-01` 30-min skew) | Needs empirical solar-noon check | **Yes** | `test_phase4_integrity.py` | Low (30-min phase alignment) | **Yes** (`WX-01` alignment) |
| **Unit Normalization** | `normalizer.py`; `units.yaml` | **Yes** | Exact (`MU*1000`, `GWh*1000`, `K-273.15`, `J/m2 / 3600`, `P_BAT/60`, vector `sqrt(u^2+v^2)`) | ERA5 vector wind underestimates scalar mean (`WX-02`) | **Yes** (`temp_k`, `solar_raw_mw` kept) | `test_milestone6_7_silver.py` | None | **Yes** (label vector wind clearly; add 50/60 Hz diesel meta) |
| **Deduplication** | `deduplication.py` lines 8–40; `engine.py` lines 156–171 | **Yes** | Exact dup removal + cross-chunk 64-bit hash; business-key dups flagged without drop | `daily_demand` conflict resolution quarantines 44 rows cleanly | **Yes** | `test_milestone5_cleaning.py` | None | Low (`SimBench` DST 4 dups unflagged) |
| **Missing Values & Quarantine** | `missing_values.py` lines 10–63 | **Yes** | Essential nulls/invalid timestamps routed to `quarantine/` (`4` rows), optional nulls preserved | **SILENT FILL RISK:** `india_renewable_modeled_hourly` fills modeled power `0.0` on null weather; `model_prep.py` imputes `99.93%`-null `DOD(%)` | **Yes** | `test_milestone5_cleaning.py` | High (`DOD(%)` artifact) | **Yes** (`DOD(%)` ffill; preserve NULL on modeled RE when weather null) |
| **Physical Clipping** | `structural.py` lines 89–98 (`ssrd` clamp); `gold_builder.py` (`solar >= 0`) | **Yes** | Clamps small numerical ERA5 negative `ssrd` (`4,381` cells); clips negative nighttime solar SCADA offsets preserving `solar_raw_mw` | Valid for SCADA offsets; >50 MW nighttime positive spikes not clipped | **Yes** (`solar_raw_mw` preserved) | `test_milestone8_reconciliation.py` | None | **Yes** (audit >50 MW nighttime Excel rows) |
| **Outlier Flagging** | `anomalies.py` lines 8–79 | **Yes** | Hybrid `IQR*3.0 -> MAD*5.0 -> Z>2.5`; flags in `outlier_flag` without removal | Chunk-scoped thresholds vary slightly per chunk | **Yes** | `test_milestone5_cleaning.py` | **Yes** if `is_statistical_anomaly` used as fault label (`anomaly_detection`) | **Yes** (clarify label semantics & compute global stats if unsupervised) |
| **Forward-Fill / Gap Protection** | `silver_builder.py` (`ESS_MAX`); `feature_builder.py` (`add_gap_aware_lags`) | **Yes** | `ESS_MAX` strictly ffilled within single daily file; `add_gap_aware_lags` enforces `dt==60s` (`0` cross-gap leaks) | Failed to ffill `DOD(%)` identically to `ESS_MAX` | **Yes** | `test_phase4_integrity.py` | `0` cross-gap leaks verified | **Yes** (ffill `DOD(%)` per file) |
| **Aggregation & Merging** | `gold_builder.py` | **Yes** | Hourly aggregation mean matches `nldc_generation_hourly`; `demand_daily` dedups cleanly | Daily→hourly `solar_clean_mw` duplicated as `solar_mw`; `diesel` joins without `unit` (`'0.0'` vs `'0'`); `source` label wrong in Jan 2024 | **Yes** | `test_milestone9_gold.py` | None | **Yes** (`source` label, `solar_clean_mw` dedup, diesel `unit` fix) |

---

## Report 5 — Complete Silver (`34`) & Gold (`12`) Table Audit

Full `46`-table structured CSV: [silver_gold_inventory.csv](file:///d:/GridGuardAi/doc/supplementary_audit/silver_gold_inventory.csv).

### 5.1 Unused, Redundant & Defective Tables Identified
- **Defective Silver Tables:**
  1. `silver/india/generation/regional_generation_reference.parquet` (`1,481` rows): Contains CEA hierarchy labels (`NORTHERN`, `REGION TOTAL`, `DELHI`, `STATE TOTAL`, `SECTOR:`, `TYPE:`) mixed into `power_station` rows (`25.34%` null cells). **Unused by any Gold, Feature, or Simulation consumer.**
  2. `silver/india/battery/battery_observations.parquet` (`367,200` rows): Leaves `depth_of_discharge_pct` un-ffilled (`99.93%` NULL).
  3. `silver/india/diesel/diesel_daily_generation.parquet` (`3,256,434` rows): Retains `unit = "0.0"` float string (preventing exact 3-key join with inventory `unit = "0"`), retains Oct 29–31 2019 `MAHARASHTRA` mislabeling across 9 DG plants, and has `777` duplicate `(date, plant_name, unit)` groups in non-DG thermal/hydro slices (`0` dups in the `24,729` `THER (DG)` rows).
  4. `silver/simbench/profiles/{Load,PowerPlant,RES,Storage}Profile.parquet` (`35,136` rows each): Each contains **`4` duplicate local timestamps** (`30.10.2016 02:00..02:45` CET DST fallback).
- **Unused Downstream Tables (`Silver` & `Gold`):**
  - `silver/equipment/pv_modules.parquet` (`21,677` rows) & `pv_inverters.parquet` (`2,343` rows) — stored in Silver, unused in Gold/Features/Simulation.
  - `silver/equipment/diesel_datasheet_pages.parquet` (`12` rows) — raw PDF page dump only; `50 Hz` Cat 3512B not structured.
  - `gold/demand/telangana_demand_weather_daily.parquet` (`3,887` rows) — built in Gold (`v2+`), not consumed by any `features/` or `model_ready/` task.
  - `gold/diesel/diesel_fleet_daily.parquet` (`24,729` rows) — consumed only as reference parameter summary in `sim_prep`; unused in ML features.
- **Duplicate/Redundant Columns:** `solar_clean_mw` and `solar_mw` are identical (`0` diffs) in both `india_demand_hourly.parquet` and `india_renewable_observations_hourly.parquet`.

---

## Report 6 — Cross-Dataset Integration & Relationship Audit

Executed directly via DuckDB over `data/versions/v3.1/` Parquets (`supp_part1.json`, `supp_part2.json`).

| Dataset A ↔ Dataset B | Join Keys & Type | Match % & Unmatched Rows | Row Multiplication | Time & Unit Compatibility | Geographic Compatibility & Physical Meaning | Implemented & Tested? |
| :--- | :--- | :--- | :---: | :--- | :--- | :--- |
| **`india_demand_hourly` ↔ `india_weather_hourly`** | `timestamp_hour = timestamp` (`LEFT JOIN`) | **`100.0%`** (`33,432 / 33,432` matched, `0` unmatched) | **`0`** (`1:1`) | Units ok; **30-min TZ offset risk** (`LST UTC+05:00` vs naive India time `WX-01`) | **Mismatch (`GEO-01`):** Single-city Hyderabad (`17.36°N, 78.48°E`) proxies All-India demand (`mean 172–194 GW`) | Implemented (`feature_builder.py`); tested (`semantic_audit.py` warning) |
| **`india_demand_daily` ↔ `india_weather_daily`** | `date = date` (`LEFT JOIN`) | **`99.97%`** (`3,887 / 3,888` matched; `1` unmatched: `2024-04-28`) | **`0`** (`1:1`) | Daily calendar date exact; ERA5 K→°C, J/m²→Wh/m² valid | **Telangana-matched only (`telangana_demand_weather_daily`):** Valid state-to-state scope, but `telangana` demand cols have `412` nulls | Implemented (`gold_builder.py`); tested (`integrity_audit.py`) |
| **`india_renewable_observations_hourly` ↔ `india_weather_hourly` / `modeled_hourly`** | `timestamp_hour = timestamp` (`LEFT JOIN`) | **`100.0%`** (`33,432 / 33,432` matched, `0` unmatched) | **`0`** (`1:1`) | `LST` vs `IST` `WX-01` skew applies to solar irradiance ramps | **Synthetic vs National (`GEO-01`):** Observed solar vs modeled Hyderabad PV `r = 0.8861`; **Observed wind vs modeled 3.4 MW `r = 0.5182`** (weak national proxy) | Implemented (`feature_builder.py`); tested (`WX-01`, `GEO-01`) |
| **`battery_operations` ↔ `india_demand_hourly`** | `date_trunc('hour', timestamp) = timestamp_hour` (`INNER JOIN`) | **`0.0%` (`0` matched hours!)** | `0` | **NO OVERLAP:** Battery is **`2019-02-13..2019-12-22`**; Hourly demand is **`2021-09-01..2025-06-24`** | Scale mismatch (`30.72 kWh` lab BESS vs `~200 GW` All-India grid); requires synthetic scaling | Not joined (`sim_prep` scales independently) |
| **`battery_operations` ↔ `india_demand_daily`** | `CAST(timestamp AS DATE) = date` (`LEFT JOIN`) | **`98.43%`** (`251 / 255` battery days match; `4` unmatched) | `0` | Daily resolution overlap exists in `2019` | National/state daily energy vs unverified single-site 1-min BESS | Not joined in pipeline |
| **`diesel_daily_generation` (`THER (DG)`) ↔ `diesel_plant_inventory`** | `(fiscal_year, plant_name, unit)` vs `(fiscal_year, plant_name)` | Strict 3-key: **`0.0%`** (`0/24,729`, `'0.0'` vs `'0'`); 2-key: **`100.0%`** (`24,729/24,729`) | **`0`** (`0` dup multiplication on 2-key) | Daily GWh (`MWh/1000`) joined to **annual static FY** MW (`capacity_granularity`) | Plant-to-plant valid across India (`11` DG plants), **except `27` rows on `2019-10-29..31` mislabeled `MAHARASHTRA`** | Implemented via 2-key in `gold_builder.py`; 3-key broken (`DEF-006`) |
| **`diesel_fleet_daily` ↔ `india_demand_daily`** | `date = date` (`LEFT JOIN` distinct dates) | **`78.06%`** (`2,142 / 2,744` diesel dates match; `602` unmatched post `2024-04-28`) | `N/A` (aggregation) | Compatible (`2018-04-01..2024-04-28` overlap; `2024-04-29..2025-10-04` diesel-only) | India national demand vs `11` grid-monitored DG stations | Cross-date reference only |
| **`solar_mw` + `wind_mw` → `renewable_total_mw`** | `1:1` row identity in `india_renewable_observations_hourly` | **`100.0%`** (`33,432 / 33,432`) | `0` | Exact MW (`max \|(solar + wind) - renewable_total\| = 0.0 MW`, `MAE = 0.0`) | Identical NLDC All-India domain | Implemented (`gold_builder.py`); Verified |
| **`nldc total_generation_mw` vs `demand_mw`** | `1:1` row identity in `india_demand_hourly` | **`99.96%` (`33,420` valid pairs)**; `corr = 0.9943`, `mean(gen-dem) = +1,912.4 MW` | `0` | Same hourly bucket; **Jan 2024 outlier: `max \|gen-dem\| = 66,482.51 MW`** (`2024-01-29 10:00`, frozen gen `154,645.48`) | Identical All-India NLDC domain (`gen >= dem` on `31,460` hrs, `< dem` on `1,960` hrs) | Audited via DuckDB (`DEF-011`) |
| **`SimBench` Assets ↔ Topology / Profiles** | `Node.id`, `LineType/DCLineType`, `Load/RES/PP/Storage.profile` | **`100.0%`** (`0` missing node/profile FKs; `6` HVDC lines map to `DCLineType`) | `0` missing (`4` DST dups in profiles) | `35,136` identical 15-min steps across all 4 profile CSVs (`2016`) | Strict German benchmark isolation (`benchmark_origin == 'SimBench_German_Benchmark'`) | Implemented (`validator.py`, `reconciler.py`); Verified (`105,814` nodes, `1` connected component) |

---

## Report 7 — Complete Physical & Scientific Validation Rule Inventory

| Domain | Rule / Physical Check | Exact Equation / Constraint | Source Assumptions & Units | Tolerance | Observed Result (`2026-12-04`) | Implemented / Verified / Approved |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Demand** | Energy vs Peak Load Factor (`demand_energy_vs_peak_load_factor`) | `total_energy_mwh <= 24 * peak_demand_mw` (`LF = total_energy_mwh / (24 * peak_demand_mw) <= 1.0`) | `1 MU = 1000 MWh`; daily All-India totals (`3,933` overlap days) | `LF <= 1.0` | **`0` implausible LF days**; mean `LF = 0.862` | Impl: Yes (`reconciler.py`) · Ver: **Yes (`PASSED`)** · App: **Yes** |
| **Demand** | State/UT Sum vs Total (`demand_state_sum_vs_total`) | `abs(sum(38 entities) - Total) / Total <= 0.02` | `38` State/UT/utility MU cols; `93.46%` mean coverage; unreported left `NULL` | `<= 2%` rel diff | Mean rel diff **`0.1879%`**, `3,896/3,912` within `2%` (`max 26.57%`) | Impl: Yes (`reconciler.py`) · Ver: **Yes (`PASSED`)** · App: **Yes** |
| **Solar** | Nighttime Negative SCADA Offset Clipping | `solar_mw = solar_clean_mw = max(solar_raw_mw, 0.0)` | Negative nighttime SCADA offsets (`305,929` `ALL_IND_SOLAR\|P` rows, `499` `Solar` rows) | Raw preserved separately | Clipped `MAE = 0.0 MW` (`0` paired diffs `>50 MW`) | Impl: Yes (`gold_builder.py`, `reconciler.py`) · Ver: **Yes** · App: **Yes** |
| **Solar** | Nighttime Positive Spikes (`> 50 MW`) | Flag solar > `50 MW` at nighttime (`01:00–03:00` / low elevation) | `351,847` raw NLDC rows > `50 MW` at night (`nighttime_solar_anomaly_gt50mw`) | Audit flag only | Retained flagged; raw Excel root cause not audited at cell level | Impl: Partial (flagged) · Ver: **No** (cause unconfirmed) · App: **No (`DEF-011`)** |
| **Wind** | Hourly Generation Bounds & Modeled Power Curve | `0 <= wind_mw <= cap`; `0 <= P_wind <= 3,370.10 kW` (IEA `3–25 m/s`) | NLDC `MW` & IEA `3.4 MW` (`50`-pt curve) driven by Hyderabad `WS10M` (`m/s`) | `wind_mw >= 0` | `0` negative rows; obs `[0.0, 38,700.99] MW`; `r(obs, modeled) = 0.5182` | Impl: Yes · Ver: **Yes (`GEO-01` warning)** · App: **Conditional** |
| **Weather** | ERA5 Daily Unit Conversion & Wind Speed (`WX-02`) | `T_c = T_k - 273.15`; `ssrd_wh = ssrd_j / 3600`; `ws = sqrt(u_mean² + v_mean²)` | ERA5 Telangana (`K`, `J/m²`, `m/s`, `[0,1]` cloud) | `T∈[15,45]°C`; `cloud∈[0,1]` | `T [17.30, 37.34]°C`; `ssrd [26.32, 325.74] Wh/m²`; ERA5 vs NASA `r_T = 0.9545` | Impl: Yes · Ver: **Yes (`WX-02` vector wind underestimate)** · App: **Conditional** |
| **Weather** | Temporal TZ Alignment (`WX-01`) | NASA `LST (UTC+05:00)` vs India `IST (UTC+05:30)` (`Δ = 30 min`) | `78.48°E` Hyderabad `LST` header | `0 min` ideal | Naive string join used (`unmatched = 0`); solar-noon alignment untested | Impl: Metadata only · Ver: **Partial (`warning`)** · App: **No (`DEF-012`)** |
| **Battery** | 4-Channel Power Balance (`BAT-01`) | `PV - P_GRID - P_BAT - LOAD = 0` (`grid_sign = -1`, `bat_sign = -1`) | `367,200` 1-min logs; units `kW`; site identity `unverified` | `< 1e-6 kW` | **`semantic_audit`: `max \|err\| = 1.78e-14 kW` (`mae = 0.0`)** vs **`reconciler.py`: `10.857 kW`** (uses `+1,+1`!) | Impl: Divergent (`reconciler` wrong) · Ver: **Yes (`BAT-01`)** · App: **No until reconciler fixed (`DEF-009`)** |
| **Battery** | SOC Bounds & Stored Energy (`BAT-02`) | `0 <= SOC <= 100`; `P_BAT_kWh = P_BAT/60`; `DELTA_ESS = (SOC/100)*ESS_MAX`; `avail_chg + avail_dischg = ESS_MAX` | Constant `ESS_MAX = 30.72 kWh`; `30` gap days (`dt != 60s`) | Exact float tol | `0` out-of-range SOC; `max \|pbat/60 - pbat_kwh\| = 1.67e-16`; `max \|chg+dischg-ess_max\| = 3.55e-15`; **`DOD(%)` `99.93%` NULL** | Impl: Partial (`DOD` skipped) · Ver: **Yes** · App: **No (`DEF-002`)** |
| **Diesel** | Capacity, Monotonic Fuel & Frequency (`DSL-01`) | `0 <= actual_gwh*1000/24 <= installed_mw`; monotonic `L/hr` vs `load%`; `freq = 50 Hz` | CHETNA `24,729` `THER (DG)` rows; `CAT C7.1` `200 ekW` | Non-negative; monotonic | `0` negative gen, `0` cap exceedances, `4/4` monotonic; **`60 Hz` C7.1 vs `50 Hz` India**; `65.81%` NULL emissions | Impl: Partial (`60 Hz` only) · Ver: **Yes** · App: **No (`DEF-006, 007, 013`)** |
| **Grid** | SimBench Voltage Levels, Graph Connectivity & FKs (`GEO-02`) | Single connected topology, `0` broken Node/LineType/DCLine/Profile FKs | `1,159` subnets (`voltLvl 1, 3, 5, 7`), German benchmark | `0` broken FKs | `105,814` nodes, `109,047` edges, **`1` connected component, `0` isolated nodes, `0` broken FKs** | Impl: Yes · Ver: **Yes** · App: **Yes (German Benchmark only)** |

---

## Report 8 — Data Governance, Provenance & End-to-End Traceability

| Governance Dimension | Observed Evidence (`2026-12-04`) | Compliance Status |
| :--- | :--- | :--- |
| **Source Ownership, Attribution & URLs** | Zero official download URLs or owning contacts exist in `config/`, `catalog/`, or `metadata/` (`UNVERIFIED` across all `17` datasets). | `FAILED` |
| **Licensing & Access Permissions** | No SPDX or dataset license files exist anywhere in `data/` or `catalog/`. Local filesystem/SQLite/Git controls only (no RBAC). | `UNVERIFIED` |
| **Immutable Raw-Data Enforcement** | Code never writes to `data/raw` or `data/reference`; however Windows Git checkout converted LF→CRLF across `266` raw CSVs (`DEF-001`). | `PARTIALLY VERIFIED` |
| **Quarantine & Correction History** | `4` rows in `data/quarantine/demand/` + `44` conflict rows (`12` dates) in `data/versions/v3.1/quarantine/gold_demand_daily_conflicts.parquet`; [demand_daily_duplicate_resolution.json](file:///d:/GridGuardAi/data/versions/v3.1/quality_reports/demand_daily_duplicate_resolution.json). | `VERIFIED` |
| **Dataset Version Lifecycle** | `v1` (`66/66`), `v2` (`v2_manifest.json` exists, dir not materialized locally), `v3` (`68/68`), `v3.1` (`68/68`), archived lineage JSONs under `metadata/versions/v3.1/`. | `VERIFIED WITH CAVEATS` |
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
- **Live Status (`2026-12-04`):** **`BLOCKED`**. `localhost:5433` ConnectionTimeout (`Docker Desktop stopped`); `v3.1` `pg_sync_status="pending"`.
- **Static Schema Inventory ([db/models.py](file:///d:/GridGuardAi/data_platform/db/models.py) `308` LOC):** **`17` tables across `6` PostgreSQL schemas** (metadata, pipeline, quality, catalog, operational summaries & scenarios — NOT multi-million-row Parquet copies):
  1. `metadata` (`2`): `logical_datasets` (`5` cols), `source_files` (`16` cols, FK→`logical_datasets`, unique path, `2` indexes)
  2. `pipeline` (`3`): `pipeline_runs` (`6`), `task_runs` (`8`, FK→`pipeline_runs`), `execution_logs` (`6`, FK→`pipeline_runs`)
  3. `quality` (`4`): `validation_results` (`9`), `duplicate_groups` (`5`), `quarantine_summaries` (`7`), `profiling_summaries` (`11`, unique table+hash)
  4. `catalog` (`3`): `dataset_schemas` (`9`), `column_dictionaries` (`10`), `units` (`4`)
  5. `energy` (`2`): `published_operational_summaries` (`6`), `equipment_references` (`5`)
  6. `gridguard` (`3`): `scenarios` (`5`), `optimization_results` (`8`, FK→`scenarios`), `simulation_records` (`8`, FK→`scenarios`)

### 9.3 DuckDB & Parquet Storage Architecture
- **Volume:** `926` total `.parquet` files (`348` Bronze `616.56 MB`, `348` Cleaned `656.24 MB`, `34` Silver v3.1 `400.7 MB`, `12` Gold v3.1 `26.55 MB`, `6` Features v3.1 `44.51 MB`, `15` Model-Ready v3.1).
- **Compression & Partitioning:** Universal **`SNAPPY`** compression; single-file per table/source (internal Row Groups for large tables, e.g., `3` row groups in `battery_operations.parquet`), no Hive directory partitioning.

---

## Report 10 — Performance, Resource Utilization & Scalability Estimates

| Benchmark / Stage Operation | Scope | Measured Time | Peak Python Memory / Engine | Observations |
| :--- | :--- | ---: | :--- | :--- |
| **`v3.1` Stages 10–16 Recorded Runtime** | `silver` (`46.565s`), `reconciliation` (`0.642s`), `gold` (`0.842s`), `features_and_models` (`9.975s`), `simulation_prep` (`0.221s`) | **`58.245s`** | Sequential single-process | **Bottleneck:** `silver` = **`79.9%`** of runtime (`CHETNA 3.25M` + `29 NLDC .xlsx`). |
| **DuckDB Scan `nldc_generation_hourly.parquet`** | `4,075,224` rows × `24` cols | **`0.034s`** | Out-of-core C++ vectorized | Sub-40ms columnar scan. |
| **DuckDB Scan `diesel_daily_generation.parquet`** | `3,256,434` rows × `27` cols | **`0.0086s`** | Column pruning C++ vectorized | Projected `actual_mwh` scan. |
| **DuckDB Scan `battery_operations.parquet`** | `367,200` rows × `17` cols | **`0.0053s`** | Column pruning | Near-instantaneous analytics. |
| **DuckDB Join `Node` ⋈ `Line`** | `105,814` × `34,772` rows | **`0.0139s`** | Hash join | SimBench graph check `< 15 ms`. |
| **PyArrow `.to_pandas()` on `battery_operations`** | `367,200` rows × `17` cols | **`1.0404s`** | **`27.13 MB`** (`tracemalloc`) | Materializing Pandas is ~**196× slower** than DuckDB SQL. |
| **Live Pytest Suite (`2026-12-04`)** | `86 passed, 1 skipped` | **`29.44s`** | Sequential pytest | Tests passed with `1` Windows symlink skip. |

- **Scalability Estimates (Extrapolated — Not Executed):**
  - At **`5 GB`** raw (~4×): Sequential `openpyxl` + Pandas `silver_builder` scales to **~`3–4 min`**.
  - At **`10 GB+`** raw (~8–10×): Eager Pandas `pd.concat` operations (`nldc_generation_hourly` at `30M+` rows) risk **OOM / multi-GB RAM spikes (> `8–12 GB`)** and **>`10 min`** bottleneck unless streamed via DuckDB `COPY ... TO ... (FORMAT PARQUET)`.

---

## Report 11 — Error Handling, Failure Modes & Reproducibility Audit

| Scenario | Implemented Behavior (`data_platform/`) | Verification / Test Evidence | Assessment |
| :--- | :--- | :--- | :--- |
| **Partial Ingestion Failure** | `_check_ingestion` fail-stop halts `run_full_pipeline` if `files_failed > 0`; SQLite logs failed record (`ingestion_status='failed'`). | Verified (`test_milestone2_ingestion.py`, `test_phase1_hardening.py`). | **Verified** |
| **Corrupted CSV / Malformed Sheet** | `csv_connector` tries fallback encodings (`utf-8`, `cp1252`, `latin1`); `missing_values.py` routes invalid essential rows to `quarantine/`. | Real-world malformed `January 2024...xlsx` quarantined `4` rows. | **Verified** |
| **Schema Drift** | `schema_snapshots` records fingerprints; `pandera_contracts` rejects invalid types/columns. | Verified in `v1` (`skipped` when partial runs bypass Stages 4–5). | **Verified with Caveats** |
| **Partial / Interrupted Parquet Write** | Stages write `.tmp` then rename via `os.replace()` + `atomic_write_text()`. | Verified (`test_phase4_integrity.py`). | **Verified** |
| **PostgreSQL Outage** | Raises `PostgresSyncError` if `sync_postgres=True`; otherwise flags `pg_sync_status="pending"`. | Live outage on `2026-12-04` surfaced cleanly. | **Verified** |
| **Idempotent Reruns & Resume** | Stage 3 skips unchanged SHA-256 files; `--from-stage` resumes downstream; **Defect:** Stage 3 overwrites global `metadata/ingestion_report.json` with `0` rows (`DEF-015`). | Observed directly in `metadata/ingestion_report.json`. | **Partially Verified** |
| **Version Restore & Determinism** | Isolated `data/versions/<ver>/` + Arrow IPC `content_sha256` (`v1=66/66`, `v3=68/68`, `v3.1=68/68`); **broken across OS checkouts for raw CSVs (`266` CRLF drift, `DEF-001`)**. | Live `--verify` passed (`2026-12-04`). | **FAILED Cross-OS Raw Determinism** |

---

## Report 12 — Full Codebase & Dependency Audit (`67` Python Modules, `12,266` LOC)

- **AST Code Metrics (`274` functions):** `0` circular imports, `0` bare `except:`, `0` hardcoded `C:\`/`D:\`/`/home/` paths, `0` `TODO`/`FIXME`, `272 / 274` typed return signatures, `20` CLI `print()` calls, `59` modern locked packages ([requirements-lock.txt](file:///d:/GridGuardAi/requirements-lock.txt)).
- **File Disposition Register:**
  - **Retain:** Core discovery, registry, connectors, profiling, validation, cleaning passes, versioning, integrity/semantic audits, DB models.
  - **Correct:** [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml) (dup key `quality_reports_dir`), [.gitattributes](file:///d:/GridGuardAi/.gitattributes) (missing CSV LF rule), `silver_builder.py` (`DOD(%)` ffill, CEA parser, CHETNA state/unit normalization), `gold_builder.py` (drop `solar_clean_mw` alias, fix Jan 2024 `source`), `reconciler.py` (`(-1,-1)` battery signs), `model_prep.py` (drop constants, gate fault target), `sim_prep.py` (versioned `simulation_report.json`), `observability.py`, `pdf_connector.py` (size/page limits).
  - **Merge/Consolidate:** `simbench_connector.py` (`11` LOC wrapper); `run_*.py` shims (`10` thin files); unreferenced `prefect_flow.py` (`79` LOC).
  - **Obsolete / Empty Placeholders:** `data_platform/deduplication/`, `integration/`, `lineage/`, `quality/` (`0` files each); stale `v2_manifest.json` if unmaterialized `v2` is superseded.

---

## Report 13 — Final Readiness Assessment (13 Separate Decisions)

| # | Audit Area | Verdict | Implemented | Verified | Approved | Blocking Evidence / Query Rationale |
|---:|---|---|---|---|---|---|
| **1** | **Data Collection** | **`PARTIALLY VERIFIED`** | Yes (`320` files) | Yes | **No** | `CAT C7.1` is 60 Hz vs 50 Hz India grid, `3512B` 50 Hz PDF unparsed, SimBench is German only, battery has 0 overlap with hourly demand. |
| **2** | **Data Provenance** | **`PARTIALLY VERIFIED`** | Partial | Yes | **No** | Zero external URLs/licenses documented; `266/320` disk CSVs fail SHA-256 vs registry (CRLF checkout drift). |
| **3** | **Bronze Layer** | **`VERIFIED WITH CAVEATS`** | Yes (`348` tables) | Yes | **Conditional** | `12,496,702` rows intact; `metadata/ingestion_report.json` overwritten by `0`-row idempotent rerun. |
| **4** | **Cleaning Layer** | **`VERIFIED WITH CAVEATS`** | Yes (`4` passes) | Yes | **Conditional** | Exact row conservation (`12,496,570` + `4` + `125` + `1` + `2`); misses CEA headers & `DOD(%)` ffill. |
| **5** | **Silver Layer (`v3.1`)** | **`PARTIALLY VERIFIED`** | Yes (`34` tables) | Partial | **No** | Mixed CEA headers, un-ffilled `DOD(%)`, CHETNA Oct-19 state swaps, `'0.0'` vs `'0'` diesel unit IDs, `4` SimBench DST dups. |
| **6** | **Gold Layer (`v3.1`)** | **`VERIFIED WITH CAVEATS`** | Yes (`12` tables) | Yes | **No** | `12/12` PKs pass (`587,932` rows); `99.93%` NULL `DOD(%)`, `65.81%` NULL emissions, Oct-19 state corruption, Jan-24 frozen gen, dup `solar_clean_mw`. |
| **7** | **Cross-Dataset Integration** | **`PARTIALLY VERIFIED`** | Yes | Yes | **No** | Battery–Hourly Demand has `0` overlap; strict 3-key diesel join gets `0` matches; Hyderabad wind vs NLDC `r=0.5182`; `WX-01` TZ naive. |
| **8** | **Physical Validation** | **`VERIFIED WITH CAVEATS`** | Yes | Yes | **Conditional** | `semantic_audit` (`0.0 kW` residual) vs `reconciler.py` (`10.857 kW` sign bug); `CAT C7.1` 60 Hz; nighttime >50 MW solar telemetry unverified at workbook level. |
| **9** | **Pipeline Engineering** | **`FAILED`** | Yes (`20` stages) | Yes | **No** | `v3.1` partial execution skips Stages 1–5 (`data_pipeline_validated=false`, `production_ready=false`); missing `simulation_report`; dup `pipeline.yaml` key. |
| **10** | **Database Integration** | **`BLOCKED`** | Yes (`17` ORM + `6` SQLite) | SQLite Yes / PG **BLOCKED** | **No** | Live PostgreSQL 17 (`localhost:5433`) unreachable (`Docker Desktop stopped`, `pg_sync_status='pending'`). |
| **11** | **Security** | **`VERIFIED WITH CAVEATS`** | Yes | Static Yes | **Conditional** | `0` secrets, `0` unsafe YAML, `0` `shell=True`, `_esc()` DuckDB hygiene; lacks PDF caps & CSV formula escaping. |
| **12** | **Reproducibility** | **`FAILED`** | Yes (`versioning.py`) | Yes | **No** | Artifact manifests pass (`v1=66/66`, `v3=68/68`, `v3.1=68/68`), **but `266/320` raw CSVs fail SHA-256 on Windows** & `v2` unmaterialized. |
| **13** | **Overall Data Pipeline Release (`v3.1`)** | **`FAILED`** | Yes | Yes | **No** | Blocked by failed release gate, `BLOCKED` live PostgreSQL verification, CRLF drift, `99.93%` NULL `DOD(%)`, CHETNA Oct-19 bug, CEA mixed headers, and missing provenance. |

---

## P0–P3 Prioritized Recommendations (All `16` Defects Tracked in `defect_register.csv`)

- **P0 (Release Blockers):**
  1. Enforce `*.csv text eol=lf` in [.gitattributes](file:///d:/GridGuardAi/.gitattributes) and restore LF on raw CSVs (`DEF-001`).
  2. Forward-fill `DOD(%)` per daily file in Silver/Gold, drop constant features & block supervised fault training claims without real fault labels (`DEF-002`, `DEF-003`).
  3. Remove duplicate `quality_reports_dir` in [config/pipeline.yaml](file:///d:/GridGuardAi/config/pipeline.yaml#L43-L57), emit versioned `simulation_report.json`, start Docker PG 17 (`alembic upgrade head`), run full `Stages 1–20` for `v4`, and verify `data_pipeline_validated=true` & `pg_sync_status='synced'` (`DEF-004`, `DEF-005`).
- **P1 (High-Priority Data Quality & Scientific Fixes):**
  1. Normalize diesel `unit` IDs (`'0.0'`→`'0'`), repair Oct 29–31 2019 `MAHARASHTRA` mislabeling (`DEF-006`), and separate zero-generation `0.0` from missing emission factors (`DEF-007`).
  2. Parse CEA `regional-generation.xls` hierarchy statefully (`DEF-008`).
  3. Align `reconciler.py` battery balance to `PV - P_GRID - P_BAT - LOAD = 0` (`< 1e-6 kW`, `DEF-009`).
  4. Relabel Jan-2024 NLDC Report rows distinctly from `nldc_scada_hourly_agg` and audit `2024-01` frozen `total_generation_mw` + >50 MW nighttime solar Excel rows (`DEF-011`).
- **P2 (Scientific, Equipment & Metadata Hygiene):**
  1. Empirically check solar-noon alignment (`WX-01`) & annotate vector-mean ERA5 wind (`DEF-012`).
  2. Extract `50 Hz` Cat `3512B` parameters (`LEHE1245-05.pdf`), tag `60 Hz` on Cat `C7.1` (`DEF-013`), add step-index/UTC over SimBench DST dups (`DEF-014`), archive run-scoped ingestion reports & drop duplicate `solar_clean_mw` alias (`DEF-015`).
- **P3 (Governance, Hardening & Code Cleanup):**
  1. Document official source URLs/licenses, clean up empty `data_platform` dirs, add PDF size caps & regression tests (`DEF-016`).
