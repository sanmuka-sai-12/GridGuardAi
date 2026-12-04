# GridGuardAI v4 — `ML-SOLAR-01` Closure Report

- **Blocker ID:** `ML-SOLAR-01` (Winter `19:00 IST` Dark-Sky Solar Corruption & Stratified Evaluation Breakdown)
- **Status:** `CLOSED` (`VERIFIED`)
- **Policy Version:** `v4_b04_ml_solar_01_target_hygiene`

## 1. Root Cause & Fix Summary

Prior `v4` night filtering masked `20:00–04:00` and flagged `> 500 MW` only in those hours, allowing winter sunset/dusk corruption at `19:00 IST` (including `Dec 14–16, 2024` spikes up to `6,061.35 MW` at zero concurrent irradiance) to enter `solar_forecasting` and `renewable_forecasting` splits without stratified daylight/nighttime/extreme-daylight reporting.

### Implemented Code Changes
1. **`data_platform/transformations/gold_builder.py`**
   - Added `_to_naive_ist_series()` and `is_suspicious_winter_twilight(timestamp, solar_mw, irradiance_18, irradiance_19)`.
   - Updated `_add_v4_hourly_quality_flags()` to perform concurrent IST-aligned `merge_asof` (`direction="backward"`, `tolerance=1h`) against `nasa_weather_hourly`, populating:
     - `solar_irradiance_missing_flag` (never treats `NaN` irradiance as `0`)
     - `solar_twilight_corruption_flag` (winter `19:00 IST` `solar_mw > 500 MW` under valid concurrent zero irradiance, preserving summer dusk)
     - `solar_physical_consistency_flag` (enumerated audit label)
   - Propagated all three flags to `india_renewable_observations_hourly.parquet` while preserving raw Gold `solar_mw` unmutated.
2. **`data_platform/feature_engineering/feature_builder.py`**
   - Propagated `solar_irradiance_missing_flag`, `solar_twilight_corruption_flag`, and `solar_physical_consistency_flag` into `solar_features.parquet` and `wind_features.parquet`.
   - Added `solar_twilight_corruption_flag` to `_solar_lag_src` causal lag masking so corrupted winter dusk values do not leak into subsequent causal lags.
3. **`data_platform/model_preparation/model_prep.py`**
   - Excluded all three new quality flag columns from model feature matrices (`_METADATA_EXCLUDE_COLS`).
   - Updated `_apply_v4_target_quality_policy()` to exclude `solar_twilight_corruption_flag` rows for `solar_forecasting` and `renewable_forecasting` and emit `excluded_row_dispositions.json` per task.
   - Added `_compute_solar_eval_block()` and `_build_solar_evaluation_blocks()` to emit `all_hours_test`, `daylight_only_test`, `nighttime_only_test` (`r2: null` when target variance `<= 1e-12`), and `extreme_p90_daylight_test` into `dataset_version.json`.

## 2. Live Gold & Model-Ready Verification

### 2.1 Gold Physical Consistency Breakdown (`india_renewable_observations_hourly.parquet`, `33,432` rows)
- `solar_irradiance_missing_flag == True`: `0`
- `solar_twilight_corruption_flag == True`: **`34`** rows (`months = {12: 20, 11: 8, 10: 6}`, `hour = {19: 34}`)
- `solar_physical_consistency_flag`:
  - `consistent`: `32,818`
  - `nighttime_corrupt_gt500mw`: `524`
  - `solar_freeze`: `56`
  - `winter_twilight_zero_irradiance_gt500mw`: `34`
- Raw Gold preservation verified for `2024-12-14/15/16 19:00:00`: `5427.29 MW`, `6061.35 MW`, `5499.5 MW` retained with `solar_twilight_corruption_flag=True` and `solar_physical_consistency_flag="winter_twilight_zero_irradiance_gt500mw"`.

### 2.2 Regenerated Model-Ready Splits & Dispositions

| Task | Train / Val / Test (Total) | Excluded Rows | Dec 14–16 19:00 IST Count | Chronological & Zero Leakage |
| :--- | --- | ---: | ---: | --- |
| `solar_forecasting` | `22,862 / 4,899 / 4,899` (`32,660`) | `637` (`23` SCADA, `524` night corrupt, `34` winter twilight, `56` solar freeze) | `0` (`124` May 18:00 preserved) | `True`, `0` leaked flags/target, `18` features |
| `renewable_forecasting` | `22,687 / 4,861 / 4,862` (`32,410`) | `875` (`23` SCADA, `524` night corrupt, `34` winter twilight, `238` wind freeze, `56` solar freeze) | `0` | `True`, `0` leaked flags/target, `20` features |
| `demand_forecasting` | `23,354 / 5,004 / 5,005` (`33,363`) | `55` | — | `True`, `0` leaked flags/target, `21` features |
| `wind_forecasting` | `23,170 / 4,965 / 4,966` (`33,101`) | `305` | — | `True`, `0` leaked flags/target, `16` features |
| `anomaly_detection` | `257,039 / 55,081 / 55,080` (`367,200`) | `0` | — | `True`, `0` leaked flags/target, `26` features |

### 2.3 Stratified Solar Evaluation Blocks (`dataset_version.json`)

| Task | Block | Sample Count | MAE | RMSE | R² | Actual Mean / Max |
| :--- | :--- | ---: | ---: | ---: | ---: | --- |
| `solar_forecasting` | `all_hours_test` | `4,899` | `1518.8948` | `2634.2763` | `0.9864` | `18389.8495` / `64701.19` |
| `solar_forecasting` | `daylight_only_test` | `2,760` | `2298.815` | `3456.325` | `0.9731` | `32594.9459` / `64701.19` |
| `solar_forecasting` | `nighttime_only_test` | `1,736` | `380.9932` | `492.4781` | `null` | `0.0` / `0.0` |
| `solar_forecasting` | `extreme_p90_daylight_test` | `276` | `1505.1264` | `4436.9896` | `-10.1094` | `61623.2491` / `64701.19` |
| `renewable_forecasting` | `all_hours_test` | `4,862` | `2259.387` | `3122.7636` | `0.9797` | `27278.9406` / `81418.07` |
| `renewable_forecasting` | `daylight_only_test` | `2,735` | `3019.8304` | `3905.5514` | `0.9653` | `40429.2897` / `81418.07` |
| `renewable_forecasting` | `nighttime_only_test` | `1,727` | `1139.0486` | `1451.5342` | `0.9094` | `10464.9572` / `27963.48` |
| `renewable_forecasting` | `extreme_p90_daylight_test` | `274` | `1815.2127` | `2389.8194` | `0.3469` | `69090.6186` / `81418.07` |

## 3. Automated Test & Manifest Evidence

- `tests/unit/test_v4_pipeline_fixes.py::test_ml_solar_01_winter_twilight_detection_preservation_and_eval_blocks` — **`PASSED`** (`8/8` tests in `test_v4_pipeline_fixes.py` passed; `109 passed, 1 skipped` full suite).
- `v4_manifest.json` refreshed (`72/72` artifacts verified via `data_platform.versioning --verify v4`) and re-locked to `LAPTOP-03U2G1O3\kudir:(R)`.
