# GridGuardAI — Data Quality, Physics Validation & ML Audit Report

This report consolidates all verified pipeline quality fixes (`v5.1`), **Release A (Improvements 1–5)** verification findings, and the **Improvement 6 (`8`-Task ModelReady Feature, Target & Temporal Leakage Audit)** evaluated against the frozen `v5.1` baseline (`2026-12-06`).

---

## 1. Critical `v5` Defects Resolved in `v5.1`

| Area | Resolution & Observed Outcome |
| :--- | :--- |
| **Cleaning Deduplication Config** | Fixed `cleaning/engine.py` to honor `drop_exact_duplicate_rows: false` (`substation_load.yaml`), preserving all `8,760` Godishala rows cleanly (`rows_in = 8,760 -> accepted = 8,760`). |
| **Godishala 33/11 kV Substation** | Reconstructed Excel serial dates (`1899-12-30` origin) and block forward-fill before deduplication, producing `8,760/8,760` continuous `2021` IST hours, `0` duplicates, three-phase physics `MAE = 0.000000 kW`, and clamped max humidity `100.0%`. |
| **CEA Daily Power Outages** | Excluded `13,089` non-domestic Bhutan rows, collapsed `79,766` duplicate groups cleanly (`2,571,131` unique unit-days), cleared stale `expected_sync_date < date`, and raised daily outage correlation vs `grid_sentinel_study1_daily` from **`r = 0.6765` → `r = 0.9725`**. |
| **Grid Sentinel Leakage Removal** | Stripped `143` leaked daily summary columns from `india_grid_hourly` (`46,728` continuous hours; `r = 0.9643` vs NLDC at `lag 0h`) and `6` daily max metadata cols from `grid_sentinel_scada_15min` (`70,044` rows), gating PSP storage post-`2026-06-01`. |
| **Open-Meteo Weather TZ & Coverage** | Preserved `timestamp_utc` alongside bijective `timestamp_ist` (`+19,800s`, `0` mismatches across `350,688` ERA5 + `175,320` Forecast Archive rows) with explicit `forecast_horizon_verified = False`. |
| **CEEW Smart Meters** | Reconciled `21,393,969` 3-min rows against daily sums (`44,524/44,610` within `1e-3 kWh`, `MAE = 0.000031 kWh`), normalizing `ceew_15min` (`147,648`) and `ceew_hourly` (`36,912`) by `active_meter_count` while retaining power-cut flags. |
| **NASA RW & UCF ALT Batteries** | Separated UCF ALT (`53.52M` rows → `9,926` continuous discharge segments, `has_verified_soh_label=False`) from Indian microgrid `battery_operations.parquet`; built cell-grouped NASA `RW9`/`RW10`/`RW11` clean events (`141,455` rows). |

---

## 2. Energy-Specific Physics Validation Engine (`IMP-03` — 22 Rules)

Executed across all 8 energy domains (`demand`, `solar`, `wind`, `battery`, `diesel`, `weather`, `grid`, `power_balance`) using verified equipment curves, datasheet limits, YAML rules, and physical identities (`reports/release_a/energy_physics_validation_report.json`):

- **Summary Classification:** **`13 PASS` · `4 VALID_EVENT` · `4 SUSPICIOUS` · `1 INVALID`** (**Gate Status: FAIL**)
- **`INVALID` Blocking Defect Found (`SOL-001`):**
  - `gold/renewable/india_renewable_observations_hourly.parquet` (`33,432` rows) contains **`10,454` rows** where `solar_mw > 0` while `astronomic_night_flag = True` (`6,069` rows `> 50 MW`, peaking at **`64,300.61 MW`**, e.g. `2024-04-24 20:00..23:00`). Upstream nighttime masking failed to clamp all astronomic-night residual/corrupted telemetry, directly affecting `solar_forecasting` target hygiene.
- **`VALID_EVENT` Operational Events Preserved (Not Zero-Corrupted):**
  - `DEM-001`: `23` documented SCADA outage hours (`india_demand_hourly`).
  - `DEM-004`: `28,756` hours with `zero_voltage_count > 0` power cuts (`ceew_hourly`).
  - `BAT-001`: `0` invalid rows across `367,200` `battery_operations` rows (`SOC + instantaneous_dod == 100%`, `E_stored == ESS_max * SOC / 100`), with `30` calendar gap boundary events preserved.
  - `GRD-001`: `14,856` 15-min intervals outside `[49.90, 50.05]` Hz IEGC band (`0` invalid outside `[45, 55]` Hz).
- **`SUSPICIOUS` Flagged Anomalies (`4` rules):** `WND-003` (`282` wind SCADA freeze rows), `DSL-002` (`6,225` CHETNA vendor-flagged/overload/negative rows), `BAL-001` (`2,589` Grid Sentinel SCADA generation/exchange imbalances > tolerance), `BAL-003` (`106,250` `battery_operations` nodal power balance sign/tolerance residuals).
- **Clean `PASS` (`13` rules):** `DEM-002`, `DEM-003` (`Godishala`), `SOL-002`, `WND-001` (Betz limit `Cp <= 0.593`), `WND-002`, `BAT-002` (NASA `SOH == 100*Q/Q0`), `DSL-001` (`50Hz` curves), `WTH-001`, `WTH-002`, `GRD-002`, `GRD-003` (`SimBench`), `GRD-004` (`Dist-752`), and `BAL-002` (Grid-India 5-region sum identity).

---

## 3. Intelligent Missing-Data & Temporal Continuity (`IMP-04`)

- **Gate Status:** **PASS** (`395` missingness/outage signals classified across `10` domain categories; `16` outage/structural categories protected with explicit no-silent-zero-fill policies in both JSON and `quality.missing_data_events`).
- **Temporal Continuity Check across Core Gold Time Series:**
  - `india_demand_hourly.parquet`: **CONTINUOUS** (`1.0h` cadence, `0` gaps)
  - `godishala_substation_hourly.parquet`: **CONTINUOUS** (`1.0h` cadence, `0` gaps)
  - `ceew_hourly.parquet`: `HAS_GAPS` (`5` gap events, max `73.0h`)
  - `grid_sentinel_scada_15min.parquet`: `HAS_GAPS` (`22` gap events, max `48.25h`)
  - `battery_operations.parquet`: `HAS_GAPS` (`30` gap events, max `216.02h`)

---

## 4. Cross-Layer Energy Reconciliation (`IMP-05`)

- **Legacy Reconciliation (`run_milestone8`):** `18 / 18 PASSED`
- **Release A Deep Reconciliation (`run_cross_layer_reconciliation`):** **`33 / 33 PASSED` (`0` WARNING, `0` FAIL)**
  - **Bronze Ingestion Equation (`REC-ROW-001`):** `462` source files, `494` Bronze records, `0` failed; row balance exact (`91,034,477 + 10,486 + 125 + 2 + 41 = 91,045,131`).
  - **Energy Integral Conservation ($E = \sum P \cdot \Delta t$):**
    - `REC-ENG-001` (CEEW `21.39M` rows → `ceew_15min` & `ceew_hourly`): `365,313.45 kWh` exact (`0.0000%` diff).
    - `REC-ENG-002` (Godishala Silver → Gold): `18,658.68 MWh` exact (`0.0000` diff).
    - `REC-ENG-003` (NLDC Demand Gold vs Renewable Gold): `solar_mu_diff = 0.0000`, `wind_mu_diff = 0.0000`.
    - `REC-ENG-004` (Grid Sentinel Silver → Gold 15-min): `3,533,283.66 MU` exact (`0.0000` diff).
    - `REC-ENG-005` (POSOCO vs Grid Sentinel overlap): `2,668` pairs, median abs rel diff = **`0.000%`**.
  - **SI Units & UTC/IST Offsets:** `MU ↔ MWh`, `km/h ↔ m/s`, `degF ↔ degC`, `GWh ↔ MWh`, and UTC/IST (`+19,800s` naive / `0s` tz-aware instant parity) all `0` mismatches.
  - **All `8` ModelReady Split Row Sums:** Exact match across `train + val + test`.

---

## 5. Deep 8-Task `ModelReady` Leakage & Readiness Audit (`IMP-06`)

Audited all `8` tasks (`reports/release_a/model_ready_leakage_audit_report.json` + per-task contract JSONs under `reports/release_a/contracts/`):

| Task | Horizon | Target | Predictors | Splits (`Tr/Va/Te`) | Ridge / ML Baseline | Release A Audit Verdict | Key Finding / Constraint |
| :--- | :--- | :--- | ---: | ---: | :--- | :--- | :--- |
| **`grid_sentinel_demand_forecasting`** | `1h_ahead` | `national_hourly_demand_mw` | `33` | `32,708 / 7,009 / 7,010` | Ridge `R² = 0.9819` (`RMSE 2,819.28`) | **PASS_CLEAN** | Strict chronology; exact `lag_1h(t) == y(t-1h)` (`32,707/32,707`); 4-metro ERA5 + `t-1d` outages lagged |
| **`godishala_feeder_substation_forecasting`** | `1h_ahead` | `power_kw` | `22` | `6,131 / 1,314 / 1,314` | Ridge `R² = 0.8837` (`RMSE 378.20 kW`) | **PASS_CLEAN** | Strict chronology; exact `lag_1h` (`6,130/6,130`); local substation weather & V/I/PF lagged (`1`-yr span) |
| **`demand_forecasting`** | `1h_ahead` | `demand_mw` | `21` | `23,354 / 5,004 / 5,005` | Ridge `R² = 0.9614` (`RMSE 4,343.29`) | **PASS_WITH_CAVEATS** | Exact `lag_1h` (`23,345/23,345`); Hyderabad MERRA-2 single-cell spatial proxy for All-India |
| **`solar_forecasting`** | `1h_ahead` | `solar_mw` | `18` | `22,862 / 4,899 / 4,899` | Ridge `R² = 0.9864` (Daylight `0.9731`) | **PASS_WITH_CAVEATS** | Exact `lag_1h` (`22,784/22,784`); spatial MERRA-2 proxy + upstream `SOL-001` nighttime solar residuals |
| **`wind_forecasting`** | `1h_ahead` | `wind_mw` | `16` | `23,170 / 4,965 / 4,966` | Ridge `R² = 0.9834` (`RMSE 709.33`) | **PASS_WITH_CAVEATS** | Exact `lag_1h` (`23,156/23,156`); Hyderabad MERRA-2 spatial proxy |
| **`renewable_forecasting`** | `1h_ahead` | `renewable_total_mw` | `20` | `22,687 / 4,861 / 4,862` | Ridge `R² = 0.9797` (`RMSE 3,122.76`) | **PASS_WITH_CAVEATS** | Exact `lag_1h` (`22,605/22,605`); Hyderabad MERRA-2 spatial proxy |
| **`anomaly_detection`** | `current_step` | `is_anomalous` | `26` | `257,039 / 55,081 / 55,080` | RF `F1 = 0.6865`, `ROC-AUC = 0.9000` | **PASS_WITH_CAVEATS** | `SYNTHETIC_OUTLIER_LABEL_NO_CONFIRMED_FAULTS`: `has_confirmed_fault_labels=False` (`0` real faults) |
| **`nasa_battery_soh_cell_grouped`** | `current_step` | `soh_percent` | `23` | `47,741 / 47,224 / 46,490` | Ridge `R² = 0.7777` (`MAE 5.79%`) | **FAIL_LEAKAGE_DETECTED** | **`PROTOCOL_INDEX_PROXY_LEAKAGE`**: retains cumulative lab counters `mat_step_index` (`r=-0.9701`) and `event_order_type` (`r=-0.9739`) |

---

## 6. Pending Unsupported Datasets (`3` NetCDF `.nc` Files)
- `modelled-historical-hourly-renewable_output.nc`, `solar_capacity_factor_2022.nc`, `wind_capacity_factor_2022.nc` remain excluded from the main `.venv` (`requirements-lock.txt` preserved) and registered in `source_provenance.yaml` as `pending_sandbox_inspection` using an isolated `xarray` + `h5netcdf` check prior to any future `v5.2` promotion.
