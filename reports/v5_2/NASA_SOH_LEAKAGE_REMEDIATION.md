# NASA Battery SOH Leakage Remediation (`v5.2`)

- **Run ID:** `rem_v5_2_20261206T114623Z` · **Timestamp:** `2026-12-06T11:46:28Z`
- **Policy Module:** `data_platform/ml_readiness/nasa_feature_policy.py` (enforces both `NASA_EXCLUDED_FEATURES` AND explicit 21-feature allowlist `NASA_APPROVED_FEATURES`)
- **Excluded Predictors:** `mat_step_index` (`r = -0.9701`), `event_order_type` (`r = -0.9739`)
- **Leakage Audit Verdict (`v5.2`):** **`PASS_CLEAN`**

## Old vs New Ridge Baseline (`RW9` Train -> `RW10` Val -> `RW11` Unseen Cell Test)
| Model | Features | RMSE (%) | MAE (%) | R² |
| :--- | ---: | ---: | ---: | ---: |
| **Old `v5.1` (With Step/Order Leakage)** | `23` | `6.7699` | `5.7908` | `0.7777` |
| **New `v5.2` (Leakage-Free 21 Physics Features)** | `21` | **`9.8534`** | **`7.2937`** | **`0.5291`** |

## Rebuilt Artifacts (`data/versions/v5.2/model_ready/nasa_battery_soh_cell_grouped/`)
- `train.parquet`, `val.parquet`, `test.parquet`, `features.parquet`, `target.parquet`, `feature_contract.json`, `leakage_audit.json`, `split_manifest.json`
