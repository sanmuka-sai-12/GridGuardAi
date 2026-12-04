# GridGuardAI v4 — Final ML-Ready Dataset Row Accounting & Solar Evaluation Audit

- **Audit Area:** `AUDIT 9 — Model-Ready Row Accounting and Special Solar Verification`
- **Audit Mode:** Strict Read-Only (`2026-12-04T23:42:00+05:30`)
- **Overall Area Status:** **`PARTIAL`** *(All 15 splits & all previously unexplained differences `14, 112, 26, 124` reconcile `100%` to exact timestamps — `PASS`; Special Solar evaluation uncovered `6,061.35 MW` winter twilight contamination at `19:00 IST` and daylight vs. all-hours R² inflation — `PARTIAL`)*

---

## 1. Exact Row Disposition Ledger (All 5 Tasks, 15 Splits)

All 5 tasks reconcile **to zero unexplained rows**:

$$
N_{\text{raw}} = N_{\text{B04\_dropped}} + N_{\text{warmup}(t_0)} + N_{\text{post\_dropped/gap}(T-1)} + N_{\text{eligible}}
$$
$$
N_{\text{eligible}} = N_{\text{train}} + N_{\text{val}} + N_{\text{test}}
$$

### Reconciled Accounting Table

| Task | `N_raw` | `B04` Dropped (`N_invalid`) | `after_b04` | Warm-up `t_0` | Post-Drop `T-1h` Lag `NaN` | Total Lag-Drop (`Diff`) | `N_eligible` = Split Total | `Train / Val / Test` | Raw/Split Dup `ts` | Boundary Gap (`tr→va`, `va→te`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :---: | :--- |
| **`demand_forecasting`** | `33,432` | `55` (`23` outage, `39` freeze) | `33,377` | `1` | `13` | **`14`** | **`33,363`** | `23,354 / 5,004 / 5,005` | `0 / 0` | `1h / 1h` |
| **`solar_forecasting`** | `33,432` | `603` (`23` outage, `524` night `>500`, `77` freeze) | `32,829` | `1` | `111` | **`112`** | **`32,717`** | `22,901 / 4,908 / 4,908` | `0 / 0` | `1h / 1h` |
| **`wind_forecasting`** | `33,432` | `305` (`23` outage, `282` freeze) | `33,127` | `1` | `25` | **`26`** | **`33,101`** | `23,170 / 4,965 / 4,966` | `0 / 0` | `1h / 1h` |
| **`renewable_forecasting`** | `33,432` | `841` (`23` outage, `524` night `>500`, `77` sol-frz, `282` wnd-frz) | `32,591` | `1` | `123` | **`124`** | **`32,467`** | `22,726 / 4,870 / 4,871` | `0 / 0` | `1h / 1h` |
| **`anomaly_detection`** | `367,200` | `0` (`no B04 drop`) | `367,200` | `0` | `0` | **`0`** | **`367,200`** | `257,039 / 55,081 / 55,080` | `0 / 0` | `1m / 1m` |

### Exact Root Cause Proof for `14, 112, 26, 124`
- Every single difference (`14`, `112`, `26`, `124`) comes strictly from **`persistence_col` (`lag_1h` / `solar_lag_1h` / `wind_lag_1h` / `ren_lag_1h`) `dropna` at [model_prep.py](file:///d:/GridGuardAi/data_platform/model_preparation/model_prep.py#L365-L366)** combined with **gap-aware lag masking** in [feature_builder.py](file:///d:/GridGuardAi/data_platform/feature_engineering/feature_builder.py):
  - **Demand (`14`):** `1` initial warm-up row (`2021-09-01 00:00:00`) + **exact `13` recovery hours** (`2021-09-05 01:00`, `2021-09-08 12:00`, `2021-10-09 03:00`, `2021-11-21 15:00`, `2022-05-23 12:00`, `2022-07-03 13:00`, `2022-10-01 14:00`, `2024-04-25 05:00`, `2024-06-16 12:00`, `2025-01-08 09:00`, `2025-01-09 07:00`, `2025-01-10 06:00`, `2025-02-03 08:00`) whose prior hour `T-1h` was dropped for SCADA outage or demand freeze. This proves causal lags never bridge across excluded outage intervals.
  - **Solar (`112`):** `1` warm-up + `111` hours immediately following dropped night-corrupt / solar-freeze / outage hours.
  - **Wind (`26`):** `1` warm-up + `25` hours immediately following dropped wind-freeze / outage hours.
  - **Renewable (`124`):** `1` warm-up + `123` hours immediately following dropped union hours.
- Chronological split check: **0 duplicate timestamps**, **0 NaN targets**, strict `train_max < val_min` & `val_max < test_min`, scalers/medians fitted on `train` only, `0` future leakage columns.

---

## 2. Special Solar Verification (`solar_forecasting/test.parquet`, `n = 4,908`)

### Stratified Solar Baseline Metrics

| Evaluation Stratum (`test` Split) | Count `n` | Actual Mean / Std / Max (MW) | Persistence (`RMSE` / `MAE` / `R²`) | Seasonal 24h (`RMSE` / `MAE` / `R²`) | Ridge Linear (`RMSE` / `MAE` / `R²`) |
| :--- | ---: | :--- | :--- | :--- | :--- |
| **All hours (`00:00–23:00`)** | `4,908` | `18,356.55` / `22,580.21` / `64,701.19` | `7,736.55` / `4,867.55` / `0.8826` | `3,078.06` / `1,201.67` / `0.9814` | `2,632.73` / `1,517.49` / **`0.9864`** |
| **Daylight (`06:00–18:00 IST`)** | `2,758` | `32,609.01` / `21,060.51` / `64,701.19` | `10,284.52` / `8,444.63` / `0.7615` | `4,096.87` / `2,070.37` / `0.9622` | `3,457.30` / `2,298.22` / **`0.9731`** |
| **Core Solar (`07:00–17:00 IST`)** | `2,336` | `38,107.12` / `18,039.21` / `64,701.19` | `10,699.90` / `8,977.91` / `0.6482` | `4,422.11` / `2,361.94` / `0.9399` | `3,685.43` / `2,471.45` / **`0.9583`** |
| **Astronomic Night (`20:00–04:00`)** | `1,739` | `0.00` / `0.00` / `0.00` | `199.80` / `49.11` / `0.0` | `245.50` / `54.91` / `0.0` | `491.72` / `379.80` / `0.0` |
| **Twilight (`05:00 & 19:00 IST`)** | `411` | `385.21` / `635.61` / **`6,061.35`** | `2,193.60` / `1,251.21` / **`-10.9107`** | `504.44` / `224.42` / `0.3701` | `1,240.06` / `1,092.07` / **`-2.8064`** |
| **Extreme Top 10% Daylight (`>= 59,300 MW`)** | `276` | `61,623.25` / `1,331.20` / `64,701.19` | `3,509.05` / `2,634.12` / `-5.9485` | `6,628.04` / `2,089.29` / `-23.7905` | `4,440.86` / `1,505.70` / `-10.1288` |

---

## 3. Detailed Findings

### Finding `ML-ROW-01`: Complete Mathematical Reconciliation Across All `5` Tasks & `15` Splits
- **Severity:** `INFORMATIONAL`
- **Status:** **`PASS`**
- **Root Cause & Verification:** Exact discrepancy counts (`14, 112, 26, 124`) are confirmed to stem solely from `1` initial warm-up hour plus hours immediately following a B-04-excluded `T-1h` row. All `15` splits pass duplicate, null-target, and chronological separation checks.

### Finding `ML-SOLAR-01`: Unflagged Winter `19:00 IST` Twilight Corruption (`6,061.35 MW`) & All-Hours R² Inflation
- **Severity:** `HIGH`
- **Status:** **`PARTIAL`**
- **Existing Implementation:** [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py#L42) & [model_prep.py](file:///d:/GridGuardAi/data_platform/model_preparation/model_prep.py#L172) use fixed `astronomic_night_flag = hour IN (20,21,22,23,0,1,2,3,4)` and evaluate only an aggregate all-hours `R²` (`0.9864`).
- **Execution Evidence:**
  1. Fixed `20:00–04:00` is physically valid across all months at `20:00` (clean Gold medians `33.0`–`123.2 MW`) and `04:00` (`7.3`–`73.0 MW`), and preserves genuine June summer dawn/dusk at `06:00` (`2,580 MW`), `18:00` (`3,798 MW`), and `19:00` (`593.7 MW` Gujarat western sunset).
  2. However, in **winter (`2024-12-14`, `2024-12-15`, `2024-12-16` at `19:00 IST`)**, when astronomical sunset across all of India is prior to `18:30 IST` (`irradiance_lag_1h ≈ 0`), corrupted `solar_mw` spikes up to **`6,061.35 MW`** bypassed the fixed `20:00–04:00` filter and entered `solar_forecasting/test.parquet`, collapsing twilight Ridge `R²` to `-2.8064` (and Persistence to `-10.9107`).
  3. All-hours `R²` (`0.9864`) overstates core daytime forecasting accuracy (`07:00–17:00 IST` Ridge `R² = 0.9583`; daylight `06:00–18:00` `R² = 0.9731`) because `1,739` zeroed night rows inflate total target variance.
- **Affected Files:** [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py), [model_prep.py](file:///d:/GridGuardAi/data_platform/model_preparation/model_prep.py), `data/versions/v4/model_ready/{solar,renewable}_forecasting/`.
- **Recommended Remediation:**
  1. Flag & filter zero-irradiance winter twilight spikes (`solar_mw > 500 MW` at `hour == 19` when winter months `10..2` or observed NASA irradiance == `0.0` at both `18:00` & `19:00` IST).
  2. Emit separate **`all_hours_test`**, **`daylight_only_test`**, **`nighttime_only_test`**, and **`extreme_p90_daylight_test`** metrics inside `ml_preparation_report.json` / `dataset_version.json` for `solar_forecasting` and `renewable_forecasting` (plus clamp non-negative night predictions cleanly at inference/baseline).
- **Blocks Data Pipeline Closure?:** **Yes** (mandatory solar verification item per Section 9: daylight vs. night separation and winter `19:00` anomaly).
- **Verification Procedure:** Confirm zero winter `19:00` spikes `> 500 MW` in `solar_forecasting/test.parquet` and assert `daylight_only_test`, `nighttime_only_test`, and `extreme_p90_daylight_test` blocks appear in `ml_preparation_report.json`.
