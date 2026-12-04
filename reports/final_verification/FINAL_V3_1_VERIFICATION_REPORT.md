# GridGuardAI v3.1 — Corrected Data Platform Verification Report

- **Branch**: `fix_data_pipeline`
- **Pipeline Run**: `run_20261130T052824Z_7387ad9c` (`dataset_version=v3.1`, `58.29s`, `pg_run_id=76..81`, `pg_sync_status=synced`)
- **Protected Baselines Untouched**:
  - `v1` manifest: `passed` (`66/66`)
  - `v3` manifest: `passed` (`68/68`)
- **Corrected `v3.1` Manifest**: `passed` (`68/68` via [v3.1_manifest.json](file:///d:/GridGuardAi/metadata/versions/v3.1_manifest.json))
- **Integrity Audit (`v3.1`)**: `int_audit_20261130T052934Z_11dbc9e0` -> **`passed`** (`12/12` Gold PKs valid, `0` leaked cross-gap battery lags, `pending_downstream_migrations=[]`, Alembic `0e299d0294a7 == head`)
- **Semantic Audit (`v3.1`)**: `sem_audit_20261130T052932Z_cf3d046b` -> **`passed_with_warnings`** (`WX-01`, `WX-02`, `GEO-01`, `DSL-01` explicitly documented)
- **Reconciliation (`v3.1`)**: `12/12 passed`, `0 uncertain`, `0 failed`
- **Regression Suite**: `pytest tests/ -q` -> **`86 passed, 1 skipped in 28.76s`**

## 1. Priority 1 Fix — Battery `ESS_MAX` & Derived Energy (`v3` -> `v3.1`)
- **Raw Investigation Result**: Checked all `255` CSV files in `data/raw/india/battery_reference/`: `0` files missing `ESS_MAX`, `0` missing row 0, `0` multi-capacity files; every CSV had `30.72 kWh` on row 0 only (`missing_row0_ess_max=[]`).
- **Fix Applied ([silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py))**: Forward-filled `ess_max_kwh` strictly within each individual daily CSV file (and site group if present), never across files.
- **Verified `v3.1` Recalculation**:
  - `ess_max_kwh`: `255 / 367,200` -> **`367,200 / 367,200` (100%)**
  - `ess_stored_energy_kwh`, Gold `available_charge_kwh`, `available_discharge_kwh`, Feature `remaining_energy_kwh`: `255 / 367,200` -> **`367,200 / 367,200` (100%)** (`remaining_energy_kwh` train stddev = `9.1724 kWh`)
  - `true_delta_ess_kwh`: **`0 / 367,200` (100% NULL)** -> **`367,169 / 367,200`** non-null (`97,999` distinct values in `train`, range `[-0.9315, +0.9134] kWh`, train stddev = `0.0599 kWh`; `NaN` retained at the `30` gap transitions + row 0).
  - Remaining 4 zero-variance train features (`ess_max_kwh=30.72`, `charge_efficiency=0.95`, `discharge_efficiency=0.95`, `roundtrip_efficiency=0.9025`) are true nameplate constants.

## 2. Priority 2 Fix — Solar Nighttime Positive Readings Investigation & Screening
- **Raw Excel Investigation Result**: Opened raw `.xlsx` workbooks (`June 2023.xlsx` row `70021` `2023-06-09 02:30:00` -> `15,809 MW`; `January 2024- June 2025.xlsx` rows `10344..10371` `07-03-2025..08-03-2025` -> constant stuck `64,300.61 MW`). Confirmed anomalies originate directly in raw vendor Excel sheets, NOT ingestion/parsing/aggregation.
- **Fix Applied ([silver_builder.py](file:///d:/GridGuardAi/data_platform/transformations/silver_builder.py), [gold_builder.py](file:///d:/GridGuardAi/data_platform/transformations/gold_builder.py), [reconciler.py](file:///d:/GridGuardAi/data_platform/reconciliation/reconciler.py))**: Preserved raw positive solar readings without blind zeroing while adding `nighttime_solar_flag` (`00:00-04:59` & `solar_mw > 0`), `nighttime_solar_anomaly_flag` (`> 50 MW`), and `solar_quality_flag`:
  - `valid`: `24,519` hours
  - `scada_negative_clipped`: `4,015` hours (`3,386` day/evening + `629` nighttime negative raw)
  - `nighttime_positive_anomaly_gt50mw`: `3,075` hours (also tracked in Silver: `351,847` >50 MW nighttime intervals)
  - `nighttime_low_positive_offset`: `1,823` hours (`0 < solar_mw <= 50 MW`)
- **Renewable Target Reconciliation**: `max |renewable_total_mw - (solar_mw + wind_mw)| = 0.0` across all `33,432` Gold hours; `nldc_solar_vs_all_ind_solar` = `passed` (`0.0000 MW` clipped MAE).

## 3. Priority 3 Fix — Anomaly Label Separation & Binary Model Benchmarks
- **Target Separation ([feature_builder.py](file:///d:/GridGuardAi/data_platform/feature_engineering/feature_builder.py), [model_prep.py](file:///d:/GridGuardAi/data_platform/model_preparation/model_prep.py))**:
  - Separated `is_statistical_anomaly` (`85,521` univariate cleaning outlier rows; `anomaly_label_source="cleaning_outlier_flag_only"`) from `is_confirmed_fault` (`0` rows; `has_confirmed_fault_labels=False`). Both excluded from predictor columns (`feature_columns`).
- **Untouched Test Set Comparison (thresholds tuned on `val.parquet` ONLY)**:

| Model | Val Thresh | Accuracy | Precision | Recall | F1 | FAR | ROC-AUC | PR-AUC |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `majority_test` | — | 0.7626 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | — | — |
| `linear_threshold_test` | 0.50 | 0.7690 | 0.7235 | 0.0438 | 0.0826 | 0.0052 | 0.8589 | 0.5418 |
| `logistic_regression_test` | 0.30 | 0.7813 | 0.5308 | 0.6792 | 0.5959 | 0.1869 | 0.8590 | 0.5502 |
| `random_forest_test` | 0.45 | **0.8192** | **0.5859** | 0.8143 | **0.6814** | 0.1792 | **0.9011** | **0.6571** |
| `xgboost_test` | 0.35 | 0.8007 | 0.5525 | 0.8435 | 0.6677 | 0.2127 | 0.8838 | 0.6106 |
| `lightgbm_test` | 0.30 | 0.8079 | 0.5631 | **0.8504** | 0.6776 | 0.2054 | 0.8895 | 0.6167 |

## 4. ML Task Readiness Sign-Off (`v3.1`)
- **`demand_forecasting` & `wind_forecasting`**: **APPROVED FOR MODEL EXPERIMENTATION** (causal splits & features verified; note `GEO-01` Hyderabad proxy weather & `DEM-01` 2024 demand shift).
- **`anomaly_detection` (Statistical Telemetry Outlier Detection)**: **APPROVED FOR STATISTICAL ANOMALY MODELING ONLY** (`ESS_MAX` fixed, `true_delta_ess_kwh` restored, nonlinear baseline PR-AUC `0.6571`, Recall `81.4–85.0%`; do NOT claim physical fault diagnosis without independent fault labels).
- **`solar_forecasting` & `renewable_forecasting`**: **CONDITIONALLY APPROVED FOR SENSITIVITY EXPERIMENTS** (`nighttime_solar_anomaly_flag` cleanly identifies the `3,075` raw nighttime spike hours so ML training/evaluation can filter or stratify clean vs anomalous nights cleanly).
