# GridGuardAI — Supplementary Audit Reports 1–4: Source Inventory, Pipeline Architecture, Column Audit & Transformations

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

### 2.2 Complete `12`-Milestone Mapping (`docs/`, `tests/`, `pipeline_runner.py`)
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

### 2.3 Order / Redundancy Critique
- **No logical execution inversion exists** in full runs (`M1 -> M12`).
- **Critical Partial-Run Defect:** When `run_full_pipeline(dataset_version="v3.1")` runs `V2_SUPPORTED_STAGES` (`silver` onward), Stages `1–5` (M1–M4) and `6–9` (M5) are bypassed and `observability.py` fails `data_pipeline_validated`. Furthermore, `Prefect` wrapper (`prefect_flow.py`) is an unreferenced duplicate entry point.

---

## Report 3 — Column-Level Data Audit (`12` Gold Tables & Major Silver Tables)

Full per-column telemetry (`dtype`, `unit`, `null_count`, `null_pct`, `unique_count`, `min`, `max`, `is_constant`, `is_duplicate_col`, `origin`, `suitability`) is saved in [column_level_quality.csv](file:///d:/GridGuardAi/doc/supplementary_audit/column_level_quality.csv).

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

Audited actual implementation across [structural.py](file:///d:/GridGuardAi/data_platform/cleaning/structural.py), [missing_values.py](file:///d:/GridGuardAi/data_platform/cleaning/missing_values.py), [deduplication.py](file:///d:/GridGuardAi/data_platform/cleaning/deduplication.py), [anomalies.py](file:///d:/GridGuardAi/data_platform/cleaning/anomalies.py), [engine.py](file:///d:/GridGuardAi/data_platform/cleaning/engine.py), [normalizer.py](file:///d:/GridGuardAi/data_platform/standardization/normalizer.py), `timezone_geo.py`, `silver_builder.py`, `gold_builder.py`.

| Transformation | Code Location | Implemented | Mathematically Correct? | Source Appropriate? | Raw Preserved? | Test Reference | Leakage Risk | Correction Needed? |
| :--- | :--- | :---: | :--- | :--- | :---: | :--- | :--- | :--- |
| **Structural Cleaning** | `structural.py` lines 11–100 | **Yes** | Yes (drops 100%-null `Unnamed` cols, blank rows, repeated header `col0 == col_name`) | Partially (fails on multi-row CEA hierarchy headers/subtotals) | **Yes** (Bronze untouched) | `test_milestone5_cleaning.py` | None | **Yes** (`OPM1_2` CEA parser needed in Silver) |
| **Type Conversion** | `engine.py` lines 186–189; `normalizer.py` | **Yes** | Mostly; CHETNA `unit` stayed `'0.0'` float-string in daily vs `'0'` in inventory | Partial (`unit` coercion mismatch) | **Yes** | `test_milestone6_7_silver.py` | None | **Yes** (normalize diesel `unit` strings) |
| **Date Parsing** | `normalizer.py` `parse_excel_serial_or_datetime` lines 51–72 | **Yes** | Yes (`origin="1899-12-30"`, `dayfirst` auto-detected on row 0 matching `^\d{2}[.-]\d{2}[.-]\d{4}`) | Risky if mixed formats follow row 0 inside one column | **Yes** | `test_milestone6_7_silver.py` | None | Minor (`per-value` vs `iloc[0]` format check) |
| **Timezone Conversion** | `timezone_geo.py`; `silver_builder.py` | **Yes** | Explicit `ts_utc`/`ts_ist` added to NASA weather, **but** hourly demand join uses naive timestamp (`WX-01` 30-min skew) | Needs empirical solar-noon check | **Yes** | `test_phase4_integrity.py` | Low (30-min phase alignment) | **Yes** (`WX-01` alignment) |
| **Unit Normalization** | `normalizer.py`; `units.yaml` | **Yes** | Exact (`MU*1000`, `GWh*1000`, `K-273.15`, `J/m2 / 3600`, `P_BAT/60`, vector `sqrt(u^2+v^2)`) | ERA5 vector wind underestimates scalar mean (`WX-02`) | **Yes** (`temp_k`, `solar_raw_mw` kept) | `test_milestone6_7_silver.py` | None | **Yes** (label vector wind clearly; add 50/60 Hz diesel meta) |
| **Deduplication** | `deduplication.py` lines 8–40; `engine.py` lines 156–171 | **Yes** | Exact dup removal + cross-chunk 64-bit hash; business-key dups flagged without drop | Wait: 64-bit hash collision theoretical risk; `daily_demand` conflict resolution quarantines 44 rows cleanly | **Yes** | `test_milestone5_cleaning.py` | None | Low (`gold` resolves demand conflicts; SimBench DST 4 dups unflagged) |
| **Missing Values & Quarantine** | `missing_values.py` lines 10–63 | **Yes** | Yes: essential nulls/invalid timestamps routed to `quarantine/` (`4` rows), optional nulls preserved | **SILENT FILL RISK DOWNSTREAM:** `india_renewable_modeled_hourly` fills modeled power `0.0` on null weather; `model_prep.py` imputes `99.93%`-null `DOD(%)` | **Yes** | `test_milestone5_cleaning.py` | High (`DOD(%)` artifact) | **Yes** (`DOD(%)` ffill; preserve NULL on modeled RE when weather null) |
| **Physical Clipping** | `structural.py` lines 89–98 (`ssrd` clamp); `gold_builder.py` (`solar >= 0`) | **Yes** | Clamps small numerical ERA5 negative `ssrd` (`4,381` cells); clips negative nighttime solar SCADA offsets preserving `solar_raw_mw` | Valid for SCADA offsets; >50 MW nighttime positive spikes not clipped | **Yes** (`solar_raw_mw` preserved) | `test_milestone8_reconciliation.py` | None | **Yes** (audit >50 MW nighttime Excel rows) |
| **Outlier Flagging** | `anomalies.py` lines 8–79 | **Yes** | Hybrid `IQR*3.0 -> MAD*5.0 -> Z>2.5`; flags in `outlier_flag` without removal | **Note:** Batch-scoped on chunked reads, meaning thresholds vary slightly per chunk | **Yes** | `test_milestone5_cleaning.py` | **Yes** if downstream uses `is_statistical_anomaly` as supervised target without train/test split boundary (`anomaly_detection`!) | **Yes** (clarify label semantics & compute global stats if unsupervised) |
| **Forward-Fill / Gap Protection** | `silver_builder.py` (`ESS_MAX`); `feature_builder.py` (`add_gap_aware_lags`) | **Yes** | `ESS_MAX` strictly ffilled within single daily file; `add_gap_aware_lags` enforces `dt==60s` (`0` cross-gap leaks) | Failed to ffill `DOD(%)` identically to `ESS_MAX` | **Yes** | `test_phase4_integrity.py` | `0` cross-gap leaks verified | **Yes** (ffill `DOD(%)` per file) |
| **Aggregation & Merging** | `gold_builder.py` | **Yes** | Hourly aggregation mean matches `nldc_generation_hourly`; `demand_daily` dedups cleanly | Daily→hourly `solar_clean_mw` duplicated as `solar_mw`; `diesel` joins without `unit` (`'0.0'` vs `'0'`); `source` label wrong in Jan 2024 | **Yes** | `test_milestone9_gold.py` | None | **Yes** (`source` label, `solar_clean_mw` dedup, diesel `unit` fix) |
