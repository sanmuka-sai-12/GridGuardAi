# GridGuardAI — Complete Classical Machine Learning Report (`M0–M11`, `v5.2-ml-1.0`)

- **Project:** GridGuardAI (`D:\GridGuardAi`, active branch `ml`, synced from `origin/main` @ `f368660`)
- **Dataset Source of Truth:** `v5.2` (`data/versions/v5.2/` — strictly read-only; frozen `v5`/`v5.1`/`v5.2` manifests preserved intact)
- **ML Release Version:** `v5.2-ml-1.0`
- **Release Gate Status:** **`RELEASE_READY_WITH_LIMITATIONS`**
- **Scope:** Strictly classical ML & statistical baselines (`Ridge`, `RandomForest`, `HistGradientBoosting`, `XGBoost`, `LightGBM`, conditional `CatBoost`, `ResidualLinearBoostingRegressor`, `Statistical IQR/Robust-Z`, `IsolationForest`, `LocalOutlierFactor`, Conformal/Quantile intervals). Zero Deep Learning or Quantum ML.

---

## Table of Contents
1. [M0 — Repository Readiness & v5.2 Dataset Mapping](#1-m0--repository-readiness--v52-dataset-mapping)
2. [M1 & M2 — Architecture & Formal YAML Task Contracts (12 Tasks)](#2-m1--m2--architecture--formal-yaml-task-contracts-12-tasks)
3. [M3 — Causal Feature Engineering & Preprocessing Pipelines](#3-m3--causal-feature-engineering--preprocessing-pipelines)
4. [M4 — Statistical & Linear Baseline Results](#4-m4--statistical--linear-baseline-results)
5. [M5 — Advanced Classical Machine Learning Benchmark](#5-m5--advanced-classical-machine-learning-benchmark)
6. [M6 — Microgrid Unsupervised & Statistical Anomaly Detection](#6-m6--microgrid-unsupervised--statistical-anomaly-detection)
7. [M7 — Prediction Uncertainty & Conformal Calibration](#7-m7--prediction-uncertainty--conformal-calibration)
8. [M8 — Expanding-Window Backtesting & Residual Diagnostics](#8-m8--expanding-window-backtesting--residual-diagnostics)
9. [M9 — Research & Development Studies (All 7 Investigations)](#9-m9--research--development-studies-all-7-investigations)
10. [M10 — Packaging, SHA-256 Registry & `EnergyPredictor` API](#10-m10--packaging-sha-256-registry--energypredictor-api)
11. [M11 — Known Limitations, CLI Tools & Final Test Verification](#11-m11--known-limitations-cli-tools--final-test-verification)

---

## 1. M0 — Repository Readiness & `v5.2` Dataset Mapping

### 1.1 Environment & Verified Python Stack (`.venv`, Python 3.11.7)
- `numpy 2.4.6`, `pandas 3.1.1`, `scipy 1.17.1`, `scikit-learn 1.9.1`, `xgboost 3.2.0`, `lightgbm 4.7.0`, `catboost 1.2.10`, `optuna 5.1.0`, `joblib 1.6.0`, `pyyaml 6.0.4`, `duckdb 2.0.1`, `pyarrow 26.0.1`, `pandera 0.36.0`.
- `statsmodels` and `shap` are not installed; tree/linear native weights, `sklearn.inspection.permutation_importance`, quantile GBDTs, and empirical/conformal calibration satisfy all requirements cleanly.
- Immutable pipeline verification prior to ML execution: `v5` (`110/110`), `v5.1` (`138/138`), `v5.2` (`15/15`), Alembic PostgreSQL head `c2d3e4f5a6b7`, and baseline pytest `130 passed, 2 skipped`.

### 1.2 Complete `v5.2` Dataset Mapping

| ML Task | Physical Table (`data/versions/v5.2/`) | Target | Base Features | Split / Rows (`train/val/test`) | Units | Date Range | Status | Caveats |
| :--- | :--- | :--- | ---: | :--- | :--- | :--- | :--- | :--- |
| **1A. Daily Energy Demand** | `features/demand_daily_features.parquet` | `total_energy_mu` | `13` | Chron. `2,711 / 581 / 582` | `MU` | `2013-01-01..2024-04-28` | **READY** | Separate from `peak_demand_mw` |
| **1B. Daily Peak Demand** | `features/demand_daily_features.parquet` | `peak_demand_mw` | `12` | Chron. `2,700 / 579 / 579` | `MW` | `2013-01-01..2024-04-28` | **READY_WITH_CAVEATS** | Causal peak lags built in ML runtime |
| **1C. National Hourly Demand (Flagship)** | `model_ready/grid_sentinel_demand_forecasting` | `national_hourly_demand_mw` | `33` | Chron. `32,708 / 7,009 / 7,010` | `MW` | `2019-01-01..2024-04-30` | **READY** | Cleanest national hourly series |
| **1D. NLDC Hourly Demand** | `model_ready/demand_forecasting` | `demand_mw` | `21` | Chron. `23,354 / 5,004 / 5,005` | `MW` | `2021-09-01..2025-06-24` | **READY_WITH_CAVEATS** | Single-cell Hyderabad MERRA-2 proxy |
| **2. Solar Generation** | `model_ready/solar_forecasting` | `solar_mw` | `18` | Chron. `23,275 / 4,987 / 4,988` | `MW` | `2021-09-01..2025-06-24` | **READY_WITH_CAVEATS** | `SOL-001` remediated (`0` night positives); MERRA-2 proxy |
| **3. Wind Generation** | `model_ready/wind_forecasting` | `wind_mw` | `16` | Chron. `23,170 / 4,965 / 4,966` | `MW` | `2021-09-01..2025-06-24` | **READY_WITH_CAVEATS** | Hyderabad single-point 10m wind proxy |
| **4. Battery SOH** | `model_ready/nasa_battery_soh_cell_grouped` | `soh_percent` | `21` | Cell `RW9(47,741) / RW10(47,224) / RW11(46,490)` | `%` | `2014-01-07..2014-06-02` | **READY** | `mat_step_index` & `event_order_type` excluded |
| **5A. Substation Feeder Load** | `model_ready/godishala_feeder_substation_forecasting` | `power_kw` | `22` | Chron. `6,131 / 1,314 / 1,314` | `kW` | `2021-01-01..2022-01-01` | **READY_WITH_CAVEATS** | Single year (`2021`); test = Nov–Dec |
| **5B. Urban Smart Meter Load** | `features/ceew_smart_meter_features.parquet` | `total_energy_kwh` | `20` | Chron. Bareilly `13,860 / 2,970 / 2,970` | `kWh` | `2019-05-09..2021-10-31` | **READY_WITH_CAVEATS** | `active_meter_count` fluctuates `~25–32` |
| **6. Microgrid Anomaly Detection** | `model_ready/anomaly_detection` | `is_anomalous` *(ref only)* | `26` | Chron. `257,039 / 55,081 / 55,080` | score/flag | `2019-02-13..2019-12-22` | **READY_WITH_CAVEATS** | `0` confirmed faults; statistical outliers only |
| **7. Derived Renewable Sum** | Derived Solar + Wind (`model_ready/renewable_forecasting` eval) | `renewable_total_mw` | Derived | Aligned `4,691` val / `4,738` test | `MW` | `2021-09-01..2025-06-24` | **READY_WITH_CAVEATS** | `pred_solar + pred_wind` + quadrature bounds |
| **Excluded: Diesel & SimBench** | `gold/diesel/diesel_fleet_daily` & `features/simbench_grid_features` | `None` | `0` | Excluded (`24,729` diesel; `1,159` static subnets) | — | — | **RESEARCH_ONLY** | Blocked at loader & `EnergyPredictor` |

---

## 2. M1 & M2 — Architecture & Formal YAML Task Contracts (12 Tasks)

- **Clean Subsystem Boundaries:** `data_platform/` remains untouched; all ML logic resides cleanly in `ml/`:
  - `ml/config/ml_config.yaml` (`dataset_version: "v5.2"`, `random_seed: 42`, `n_jobs: 4`, memory/runtime bounds for i7 / 16 GB RAM).
  - `ml/common/` (config & contract YAML loaders, `MLContractError`/`LeakageViolationError`/`InvalidInputError`/`ModelNotFoundError`, reproducibility/SHA-256 provenance, validation guards).
  - `ml/data_access/` (read-only Parquet loaders + boundary assertions verifying `train_max < val_min < test_min` and disjoint cell groups `train ∩ val ∩ test = ∅`).
  - `ml/tasks/` (`12` YAML contracts defining approved predictors, explicit exclusions, targets, units, acceptance criteria, and subgroups).
  - `ml/features/`, `ml/preprocessing/`, `ml/models/`, `ml/training/`, `ml/uncertainty/`, `ml/evaluation/`, `ml/research/`, `ml/registry/`, `ml/inference/`, `ml/scripts/`, `ml/tests/`.
- **Single-Source Pipeline Policy Reuse:** Direct imports of `data_platform.ml_readiness.nasa_feature_policy.validate_nasa_predictors` and `data_platform.validation.energy_physics.solar_root_cause_analyzer.compute_india_max_solar_elevation_deg`.

---

## 3. M3 — Causal Feature Engineering & Preprocessing Pipelines

### 3.1 Anti-Leakage Mechanisms
1. **Strict Causality:** All lag momentum differences/ratios, rolling regime deviations, coefficients of variation (`cv`), weather degree proxies, and 3-phase electrical proxies compute strictly from pre-`t` lagged columns (`*_lag_1h`, `*_rolling_*`) or deterministic calendar/astronomical timestamps.
2. **Train-Only Preprocessing:** `SimpleImputer(strategy="median")` and `StandardScaler` / `RobustScaler` fit strictly on `train` splits and apply `.transform()` to `val` and `test`.
3. **Critical Extrapolation Guard:** Hard feature quantile clipping (`TrainQuantileClipper` at `0.999` of `train`) was tested in M4 and **disabled (`clip_outliers=False`) for forecasting regressions** because 2022–2024 Indian demand and solar peaks exceed historical `train` maxima, causing clipped regressors to stall flat.
4. **NASA SOH Policy Compliance:** Production pipeline retains the strict audited `21`-predictor allowlist (`NASA_APPROVED_FEATURES`).

### 3.2 Verified Feature Counts After M3

| Task ID | Base Features | M3 Engineered | Total Features | Key Added Domains |
|---|---:|---:|---:|---|
| `demand_daily_energy_mu` | 13 | 8 | 21 | Cyclical DOW, 1d/7d/14d momentum & ratios, 7d CV |
| `demand_daily_peak_mw` | 12 | 8 | 20 | Cyclical DOW, peak 1d/7d/14d momentum & ratios, 7d CV |
| `demand_grid_sentinel_hourly` | 33 | 18 | 51 | Hourly harmonics, 1h/3h/24h/168h ramps, cooling/heating proxies, 4-city temp spread, outage surge |
| `demand_nldc_hourly` | 21 | 14 | 35 | Hourly harmonics, 1h/24h/168h momentum, cooling/heating degree proxies |
| `solar_generation_hourly` | 18 | 17 | 35 | NOAA India solar elevation (`deg`, `sin`), `irradiance*sin(elev)`, clearness proxy, PV temp derating |
| `wind_generation_hourly` | 16 | 15 | 31 | Cubic & squared wind speed, cut-in flag (`>=3 m/s`), gust ratio (`1h/6h`), acceleration |
| `battery_soh_rw` | 21 | 0 *(6 M9-only)* | 21 | Strict audited 21-feature NASA allowlist in production |
| `feeder_godishala_hourly` | 22 | 17 | 39 | 3-phase kVA/kW proxies, 11kV deviation, temp-humidity index, power CV |
| `feeder_ceew_bareilly` | 20 | 19 | 39 | Unit-aligned `est_feeder_energy_lag_* = energy_lag_* * active_meter_count`, voltage violation rates |
| `anomaly_battery_microgrid` | 26 | 12 | 38 | Power-balance residual, 1-min SOC/load/PV ramps, time harmonics |

---

## 4. M4 — Statistical & Linear Baseline Results

All baselines use zero target/test leakage with validation-only `Ridge` regularization (`alphas = [0.1, 1.0, 10.0, 100.0, 500.0]`):

| Task ID | Units | Persistence Test RMSE / R² | Seasonal Naive Test RMSE / R² | Ridge Base Test RMSE / R² | Ridge M3 Test RMSE / R² | Best M4 Baseline |
|---|---|---:|---:|---:|---:|---|
| `demand_daily_energy_mu` | MU | 114.34 / 0.9095 | 229.66 / 0.6347 | 88.84 / 0.9453 | **85.71 / 0.9491** | `ridge_m3` |
| `demand_daily_peak_mw` | MW | 6,290.14 / 0.8452 | 10,910.29 / 0.5343 | 4,903.64 / 0.9059 | **4,594.36 / 0.9174** | `ridge_m3` |
| `demand_grid_sentinel_hourly` | MW | 5,518.87 / 0.9307 | 6,291.06 / 0.9099 | 2,819.11 / 0.9819 | **2,815.82 / 0.9820** | `ridge_m3` |
| `demand_nldc_hourly` | MW | 6,706.39 / 0.9080 | 7,875.07 / 0.8731 | 4,343.30 / 0.9614 | **4,063.80 / 0.9662** | `ridge_m3` |
| `solar_generation_hourly` | MW | 7,629.97 / 0.8851 | 3,052.63 / 0.9816 | 2,568.57 / 0.9870 | **2,431.24 / 0.9883** | `ridge_m3` |
| `wind_generation_hourly` | MW | 801.18 / 0.9788 | 2,559.38 / 0.7833 | 709.32 / 0.9834 | **703.01 / 0.9837** | `ridge_m3` |
| `battery_soh_rw` | % SOH | 14.72 / -0.0509 *(Dummy)* | N/A *(non-lag)* | **9.801 / 0.5341** | **9.801 / 0.5341** | `ridge` |
| `feeder_godishala_hourly` | kW | 480.20 / 0.8125 | 398.87 / 0.8706 | 378.47 / 0.8835 | **362.86 / 0.8930** | `ridge_m3` |
| `feeder_ceew_bareilly` | kWh | 12.27 / -8.4425 *(per-meter)* | 12.27 / -8.4473 | 2.279 / 0.6741 | **2.119 / 0.7185** | `ridge_m3` |
| `renewable_derived_hourly` | MW | 7,504.54 / 0.8831 | 4,038.60 / 0.9661 | 2,651.25 / 0.9854 | **2,487.85 / 0.9872** | `ridge_m3` |

*Key CEEW Finding:* `energy_lag_1h` in `ceew_smart_meter_features.parquet` stores *per-active-meter* kWh (`mean ≈ 0.49`), whereas target `total_energy_kwh` is the aggregate sum (`mean ≈ 12.13`); unit-aligning via `energy_lag_* * active_meter_count` lifted `ridge_m3` test `R²` from `0.674` to `0.719`.

---

## 5. M5 — Advanced Classical Machine Learning Benchmark

Every model family underwent bounded validation-RMSE hyperparameter search; test sets were touched strictly once after validation champion selection.

### 5.1 Champion Selection & Test Performance

| Task ID | Units | Selected Champion (by Val RMSE) | Champion Test MAE | Champion Test RMSE | Champion Test R² | Gain vs Naive | Artifact Size |
|---|---|---|---:|---:|---:|---:|---:|
| `demand_daily_energy_mu` | MU | **`ridge_m3`** | 63.72 | **85.71** | **0.9491** | **+25.04%** | 0.0019 MB |
| `demand_daily_peak_mw` | MW | **`residual_linear_lgbm`** | 3,341.93 | **4,625.04** | **0.9163** | **+26.47%** | 0.0811 MB |
| `demand_grid_sentinel_hourly` | MW | **`residual_linear_lgbm`** | 1,351.96 | **1,803.58** | **0.9926** | **+67.32%** | 0.2412 MB |
| `demand_nldc_hourly` | MW | **`residual_linear_lgbm`** | 1,662.20 | **2,757.76** | **0.9844** | **+58.88%** | 0.2400 MB |
| `solar_generation_hourly` | MW | **`residual_linear_lgbm`** | 843.30 | **1,671.47** | **0.9945** | **+45.24%** | 0.2420 MB |
| `wind_generation_hourly` | MW | **`residual_linear_lgbm`** | 455.57 | **608.21** | **0.9878** | **+24.09%** | 0.0813 MB |
| `battery_soh_rw` | % SOH | **`random_forest`** | 5.28 | **7.28** | **0.7433** | **+50.57%** | 44.6024 MB |
| `feeder_godishala_hourly` | kW | **`random_forest`** | 141.97 | **324.43** | **0.9144** | **+18.66%** | 1.5284 MB |
| `feeder_ceew_bareilly` | kWh | **`residual_linear_lgbm`** | 1.607 | **2.116** | **0.7191** | **+82.75%** | 0.2365 MB |
| `renewable_derived_hourly` | MW | **`derived(res_lgbm + res_lgbm)`** | 1,068.43 | **1,766.71** | **0.9935** | **+56.25%** | *(composed)* |

### 5.2 Cross-Family Tournament Matrix (Test RMSE / R²)

| Task ID | `ridge_m3` | `random_forest` | `hist_gbm` | `xgboost` | `lightgbm` | `catboost` | `residual_linear_lgbm` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `demand_daily_energy_mu` | **85.71 / 0.949** | 460.29 / -0.467 | 469.41 / -0.526 | 502.83 / -0.751 | 474.70 / -0.561 | N/A | 85.43 / 0.949 |
| `demand_daily_peak_mw` | **4,594 / 0.917** | 26,351 / -1.717 | 27,451 / -1.948 | 28,288 / -2.131 | 27,177 / -1.890 | N/A | 4,625 / 0.916 |
| `demand_grid_sentinel_hourly` | 2,816 / 0.982 | 5,251 / 0.937 | 5,424 / 0.933 | 6,088 / 0.916 | 5,613 / 0.928 | N/A | **1,804 / 0.993** |
| `demand_nldc_hourly` | 4,064 / 0.966 | 3,608 / 0.973 | 3,180 / 0.979 | 3,533 / 0.974 | 3,195 / 0.979 | N/A | **2,758 / 0.984** |
| `solar_generation_hourly` | 2,431 / 0.988 | 4,293 / 0.964 | 4,174 / 0.966 | 4,314 / 0.963 | 4,080 / 0.967 | N/A | **1,671 / 0.994** |
| `wind_generation_hourly` | 703.0 / 0.984 | 656.5 / 0.986 | 674.6 / 0.985 | 707.2 / 0.983 | 680.3 / 0.985 | N/A | **608.2 / 0.988** |
| `battery_soh_rw` | 9.80 / 0.534 | **7.28 / 0.743** | 7.40 / 0.734 | 7.35 / 0.738 | 7.40 / 0.734 | 7.77 / 0.707 | N/A |
| `feeder_godishala_hourly` | 362.9 / 0.893 | 324.4 / 0.914 | 345.9 / 0.903 | **318.0 / 0.918** | 329.3 / 0.912 | 319.4 / 0.917 | 344.1 / 0.904 |
| `feeder_ceew_bareilly` | 2.119 / 0.718 | 2.216 / 0.692 | 2.143 / 0.712 | 2.164 / 0.706 | 2.159 / 0.708 | 2.118 / 0.719 | **2.116 / 0.719** |

---

## 6. M6 — Microgrid Unsupervised & Statistical Anomaly Detection

- **Policy Guard:** Target `is_anomalous` (`85,521` statistical outliers across `367,200` 1-min telemetry rows) represents statistical outlier heuristics, not physical BMS/protection faults (`0` fault labels). `is_anomalous` is excluded from all detectors, and all alerts explicitly emit **`is_confirmed_fault = False`**.

| Detector (Fit on `257,039` Train Rows) | Fit Time | Train Flag % | Val Flag % | Test Flag % | Test Alignment Precision / Recall / F1 vs `is_anomalous` | Verdict |
|---|---:|---:|---:|---:|---|---|
| **Statistical (`IQR 2.5× + Robust Z > 4.0 + ESS SoC bounds`)** | 0.08s | 22.16% | 14.01% | 25.71% | 0.6777 / 0.7339 / **0.7047** | **Deployable Stage 1** |
| **Isolation Forest (`150` trees, `max_samples=2048`)** | 3.19s | 5.00% | 13.43% | 25.76% | 0.5045 / 0.5474 / **0.5251** | **Deployable Stage 2** |
| **LOF Novelty (`n_neighbors=25`, `25,000` sample)** | 0.83s | — | **54.50%** | **77.78%** | 0.1300 / 0.4260 / **0.1993** | **Rejected (severe aging-drift flagging)** |
| **Two-Stage Union (`Statistical OR IsolationForest`)** | — | — | — | **36.02%** | 0.5529 / **0.8388** / **0.6665** | **Selected Production Bundle (`9.67 MB`)** |

---

## 7. M7 — Prediction Uncertainty & Conformal Calibration

`HistGradientBoostingRegressor(loss="quantile")` (`P10/P50/P90`) + CQR vs validation split-conformal calibration around champion point forecasts (`conformal_point`), with monotonic sorting (`P10 <= P50 <= P90`) and solar daylight-only residual calibration (`solar_elevation_deg > 0`, keeping nighttime exact `0.0 ± 0.0`).

| Task ID | Selected Method | Val Cov % | Test Cov % | Mean Interval Width | Rel Width % | Extreme P90 / Degraded Test Cov % |
|---|---|---:|---:|---:|---:|---:|
| `demand_daily_energy_mu` | `conformal_point` | 80.03% | **77.15%** | 176.98 MU | 4.12% | 77.97% |
| `demand_daily_peak_mw` | `conformal_point` | 79.97% | **70.81%** | 7,974.30 MW | 3.74% | 56.90% |
| `demand_grid_sentinel_hourly` | `conformal_point` | 80.00% | **76.25%** | 3,861.53 MW | 2.10% | 71.75% *(monsoon: 81.09%)* |
| `demand_nldc_hourly` | `conformal_point` | 79.98% | **75.40%** | 4,526.49 MW | 2.33% | 69.66% |
| `solar_generation_hourly` | `conformal_point` *(daylight-cond.)* | 87.97% | **74.72%** | 1,407.89 MW | 7.89% | **83.85%** *(night: 100.0%, day: 56.6%)* |
| `wind_generation_hourly` | `conformal_point` | 79.98% | **77.81%** | 1,380.80 MW | 15.30% | 62.78% |
| `battery_soh_rw` | `conformal_point` | 80.00% | **76.73%** | 14.97% | 23.02% | **77.09%** *(SOH < 80%)* |
| `feeder_godishala_hourly` | **`cqr`** | 80.82% | **79.38%** | 437.84 kW | 21.80% | **86.47%** |
| `feeder_ceew_bareilly` | **`cqr`** | 80.07% | **74.48%** | 4.55 kWh | 37.48% | 70.37% |
| `renewable_derived_hourly` | `quadrature_propagated` | — | **68.19%** | 2,234.19 MW | — | — |

---

## 8. M8 — Expanding-Window Backtesting & Residual Diagnostics

### 8.1 3-Fold Expanding-Window Backtests & Cross-Cell Sensitivity

| Task ID | Fold 1 RMSE / R² | Fold 2 RMSE / R² | Fold 3 RMSE / R² | Mean RMSE (± Std) | Mean R² |
|---|---:|---:|---:|---:|---:|
| `demand_daily_energy_mu` | 79.32 / 0.9328 | 73.29 / 0.9608 | 86.07 / 0.9446 | **79.56 (± 5.22)** | **0.9461** |
| `demand_daily_peak_mw` | 3,981.9 / 0.8983 | 3,555.0 / 0.9430 | 4,433.6 / 0.9210 | **3,990.2 (± 358.7)** | **0.9208** |
| `demand_grid_sentinel_hourly` | 1,663.8 / 0.9935 | 1,616.1 / 0.9926 | 1,730.1 / 0.9928 | **1,670.0 (± 46.8)** | **0.9930** |
| `demand_nldc_hourly` | 2,035.4 / 0.9916 | 2,659.3 / 0.9684 | 2,645.4 / 0.9863 | **2,446.7 (± 290.9)** | **0.9821** |
| `solar_generation_hourly` | 777.6 / 0.9974 | 1,155.0 / 0.9957 | 1,522.8 / 0.9953 | **1,151.8 (± 304.2)** | **0.9961** |
| `wind_generation_hourly` | 531.2 / 0.9909 | 613.6 / 0.9904 | 586.7 / 0.9884 | **577.2 (± 34.3)** | **0.9899** |
| `feeder_godishala_hourly` | 534.9 / 0.8436 | 288.9 / 0.9089 | 307.6 / 0.9171 | **377.2 (± 111.8)** | **0.8899** |
| `feeder_ceew_bareilly` | 1.789 / 0.8944 | 1.460 / 0.8028 | 2.061 / 0.7339 | **1.770 (± 0.246)** | **0.8104** |

- **NASA SOH Cross-Cell Sensitivity (`battery_soh_rw`, Strict 21 Allowlist):** `RW9 -> RW10` (`RMSE 7.08%, R² 0.7826`), `RW9 -> RW11` (`7.28%, 0.7433`), `RW10 -> RW11` (`6.94%, 0.7662`), `RW9+RW10 -> RW11` (**`6.81%, MAE 4.84%, R² 0.7753`**).
- **Residual Diagnostics:** Mean test bias `< 0.5%` on national/renewable targets; strong variance scaling in Solar (`r(|res|, |pred|) = 0.4002`), Wind (`1.67×`), and Godishala (`3.34×`); hourly lag-1 residual autocorr (`0.49`–`0.63`) reflects synoptic persistence covered by conformal intervals.

---

## 9. M9 — Research & Development Studies (All 7 Investigations)

1. **Permutation Feature Importance (Held-Out Test):**
   - `solar_generation_hourly`: #1 `solar_elevation_deg` (`+16,930 MW` RMSE), #2 `solar_lag_24h` (`+7,013 MW`), #3 `solar_dev_from_24h_mean` (`+6,973 MW`).
   - `demand_grid_sentinel_hourly`: `demand_lag_1h` (`+4,882 MW`), `demand_lag_24h` (`+4,344 MW`), `demand_ramp_1h_3h` (`+4,099 MW`).
   - `demand_nldc_hourly`: #1 `demand_dev_from_24h_mean` (`+5,968 MW`), `lag_24h` (`+5,082 MW`), `lag_1h` (`+5,016 MW`).
   - `wind_generation_hourly`: `wind_lag_1h` (`+2,165 MW`), `wind_rolling_24h_mean_24` (`+1,897 MW`), `wind_lag_24h` (`+1,737 MW`).
   - `battery_soh_rw`: `dq_dv_max_ahpv` (`+5.41% SOH`), `voltage_pdf_std` (`+4.11%`), `voltage_pdf_skew` (`+3.65%`).
   - `feeder_godishala_hourly`: `power_lag_1h` (`+223.8 kW`), `active_power_3ph_proxy_kw` (`+213.5 kW`), `power_lag_24h` (`+101.7 kW`).
   - `feeder_ceew_bareilly`: `est_feeder_energy_lag_1h_kwh` (`+1.580 kWh`), `est_feeder_energy_lag_24h_kwh` (`+0.323 kWh`).

2. **Controlled Feature Ablation (Test RMSE / R²):**
   - Removing lag features hurts every target severely: Grid Sentinel (`5,694 -> 8,269 MW`), NLDC (`3,331 -> 4,957 MW`), Solar (`2,430 -> 3,509 MW`), Godishala (`335 -> 398 kW`).
   - Full M3 features beat Contract Base-Only cleanly on Grid Sentinel (`-221 MW`), NLDC (`-80 MW`), Wind (`-16.7 MW`), and Solar (`-176 MW`, cutting sMAPE `76.1% -> 16.2%`).

3. **Robustness Stress Tests (Clean vs Degraded Test):**

| Task ID | Clean RMSE / R² | 25% Missing Aux/Weather RMSE / R² | 0.25σ Gaussian Noise RMSE / R² | 2% (+4σ) Spike RMSE / R² |
|---|---:|---:|---:|---:|
| `demand_grid_sentinel_hourly` | 1,803.6 / 0.9926 | **1,921.4 / 0.9916** | 3,251.2 / 0.9759 | 2,904.6 / 0.9808 |
| `solar_generation_hourly` | 1,671.5 / 0.9945 | 2,488.9 / 0.9878 | 2,648.9 / 0.9861 | **1,735.1 / 0.9941** |
| `wind_generation_hourly` | 608.2 / 0.9878 | **620.8 / 0.9873** | 962.6 / 0.9694 | **608.8 / 0.9877** |
| `battery_soh_rw` | 7.28 / 0.7433 | 9.69 / 0.5448 | 11.30 / 0.3811 | **7.27 / 0.7433** |
| `feeder_ceew_bareilly` | 2.116 / 0.7191 | **2.180 / 0.7019** | 2.363 / 0.6498 | **2.118 / 0.7187** |

4. **Solar Extreme P90 Investigation (`SOL-001` & Extrapolation):**
   - Test max solar (`64,701.19 MW`) exceeds train max (`51,798.77 MW`) by `+24.9%` across `660` test hours; `1,309` test hours exceed training daylight P90 (`36,927.48 MW`, test P90 mean `51,813.06 MW`).
   - Standalone trees hit training leaf ceilings (`Extreme P90 R² = -0.138` XGBoost, `-0.131` RF, `+0.010` LightGBM, `-5,657..-6,566 MW` MBE).
   - **`residual_linear_lgbm`** extrapolates cleanly via Ridge base + LightGBM residuals: **Extreme P90 `R² = +0.9109` (`RMSE = 2,249.6 MW`, `MBE = -120.0 MW`, `sMAPE = 3.07%`), Daylight `R² = 0.9900`, Night `0.0%` false positives**. Top-5 residuals reflect sharp synoptic cloud drops (e.g., `2025-04-04 16:00`).

5. **Leakage-Free NASA Battery SOH Research:**
   - Linear Ridge plateaus at `R² = 0.493` (`RW9 -> RW11`) / `0.529` (`RW9+RW10 -> RW11`). Nonlinear RandomForest achieves `0.743` (`M5`) / `0.718` (`depth=12`) on the strict 21 allowlist; adding 6 experimental M9 pulse-physics ratios yields only `+0.004–0.007 R²`, confirming the strict 21-feature production contract is sufficient.

6. **Cross-Period & Generalization Checks:** Validated across 3 expanding multi-year folds and cell-group transfer (Section 8).

7. **CPU Inference Latency, Memory & Artifact Footprints (`i7`, `16 GB RAM`):**
   - Single-row latency: `1.02 ms` (`demand_daily_energy_mu`) to `26.40 ms` (`feeder_godishala_hourly`).
   - 1,000-row batch latency: `6.31 ms` to `62.75 ms`.
   - Peak traced inference RAM (`tracemalloc`): `0.34 MB` to `1.24 MB`.

---

## 10. M10 — Packaging, SHA-256 Registry & `EnergyPredictor` API

All `11` production/caveated models are cataloged in [model_registry.json](file:///d:/GridGuardAi/artifacts/ml/metadata/model_registry.json) with 64-char SHA-256 checksums verified before `joblib.load` in [EnergyPredictor](file:///d:/GridGuardAi/ml/inference/predictor.py):

| Task ID | Task Type | Champion Model | Readiness | Features | Test Score (`RMSE` / `F1`) | Test R² | Point Artifact SHA-256 (prefix) | Interval Method |
|---|---|---|---|---:|---:|---:|---|---|
| `demand_daily_energy_mu` | regression | `ridge_m3` | `READY` | 21 | 85.71 MU | 0.9491 | `ed49ac2ce6c7` | `conformal_point` |
| `demand_daily_peak_mw` | regression | `residual_linear_lgbm` | `READY_WITH_CAVEATS` | 20 | 4,625.04 MW | 0.9163 | `bd5ce2a5ae36` | `conformal_point` |
| `demand_grid_sentinel_hourly` | regression | `residual_linear_lgbm` | `READY` | 51 | 1,803.58 MW | 0.9926 | `5e63d7416c39` | `conformal_point` |
| `demand_nldc_hourly` | regression | `residual_linear_lgbm` | `READY_WITH_CAVEATS` | 35 | 2,757.76 MW | 0.9844 | `6de341acc7c0` | `conformal_point` |
| `solar_generation_hourly` | regression | `residual_linear_lgbm` | `READY_WITH_CAVEATS` | 35 | 1,671.47 MW | 0.9945 | `6e4a2304160a` | `conformal_point` |
| `wind_generation_hourly` | regression | `residual_linear_lgbm` | `READY_WITH_CAVEATS` | 31 | 608.21 MW | 0.9878 | `f546d456a24c` | `conformal_point` |
| `battery_soh_rw` | regression | `random_forest` | `READY` | 21 | 7.28% SOH | 0.7433 | `c2b43a24b6bb` | `conformal_point` |
| `feeder_godishala_hourly` | regression | `random_forest` | `READY_WITH_CAVEATS` | 39 | 324.43 kW | 0.9144 | `1d3d4fdf7ee5` | `cqr` |
| `feeder_ceew_bareilly` | regression | `residual_linear_lgbm` | `READY_WITH_CAVEATS` | 39 | 2.116 kWh | 0.7191 | `30eb3b8e8875` | `cqr` |
| `anomaly_battery_microgrid` | unsupervised | `stat_iqr_z + isolation_forest` | `READY_WITH_CAVEATS` | 38 | F1=0.6665 *(0 faults)* | N/A | `4ef4cc6eda0a` | N/A |
| `renewable_derived_hourly` | derived_sum | `derived(res_lgbm + res_lgbm)` | `READY_WITH_CAVEATS` | *(sum)* | 1,766.71 MW | 0.9935 | *(composed)* | `quadrature` |

---

## 11. M11 — Known Limitations, CLI Tools & Final Test Verification

### 11.1 Documented Operational Limitations
1. **`RESEARCH_ONLY` Blocks:** `diesel_fleet_daily` (`25.17%` vendor-flagged) and `simbench_grid_features` (German static grid) are permanently blocked from serving (`InvalidInputError`).
2. **Microgrid Anomaly Labels:** `is_confirmed_fault` is always `False` (`0` physical fault labels). LOF excluded due to drift (`77.8%` test flag rate).
3. **Weather & Capacity Proxy Scope:** NLDC demand, solar, and wind use single-point Hyderabad MERRA-2 proxy covariates; national PV growth requires linear trend extrapolation (`ResidualLinearBoostingRegressor`).
4. **CEEW Unit & Godishala Horizon:** CEEW `energy_lag_1h` is per-meter (`est_feeder_energy_lag_*` aligns feeder sum); Godishala spans 1 year (Nov–Dec test).
5. **NASA Battery Transfer:** Limited to 3 NASA 18650 random-walk cells (`RW9/RW10/RW11`); completed pulse measurements assumed at inference.
6. **Conformal Coverage Under Growth:** Split conformal assumes stationarity; rapidly growing targets settle at `70.8%–79.4%` empirical test coverage against nominal `80%`.

### 11.2 CLI Tools & Verified Release Checks
- `.\.venv\Scripts\python.exe -m ml.scripts.inspect_datasets` — Exited `0` (dataset inspection)
- `.\.venv\Scripts\python.exe -m ml.scripts.prepare_features` — Exited `0` (feature & leakage verification)
- `.\.venv\Scripts\python.exe -m ml.scripts.train_all` — End-to-end M4 -> M5 -> M6 -> M7 -> M10 registry execution
- `.\.venv\Scripts\python.exe -m ml.scripts.evaluate_all` — End-to-end M8 backtesting -> M9 research execution
- `.\.venv\Scripts\python.exe -m ml.scripts.validate_release` — Passed all `11` registered tasks + `RESEARCH_ONLY` gate + SHA-256 verification
- `.\.venv\Scripts\python.exe -m pytest tests/ ml/tests/ -rs -q` — **`149 passed, 0 failed, 2 skipped` in `60.67s`** (2 pre-existing Windows symlink & legacy archived Silver skips)

