# GridGuardAI Model Migration Guide (v1 -> v2)

## 1. Versioning Policy
- **v1 (`data/model_ready/`):** Frozen uncorrected baseline (`metadata/versions/v1_manifest.json`). Do not overwrite.
- **v2 (`data/versions/v2/model_ready/`):** Corrected, isolated dataset version (`metadata/versions/v2_manifest.json`).

## 2. Training Input Paths (v2)
- `anomaly_detection`: `data/versions/v2/model_ready/anomaly_detection/{train,val,test}.parquet` (`validated_candidate`)
- `demand_forecasting`: `data/versions/v2/model_ready/demand_forecasting/{train,val,test}.parquet` (`provisional`)
- `solar_forecasting`: `data/versions/v2/model_ready/solar_forecasting/{train,val,test}.parquet` (`provisional`)
- `wind_forecasting`: `data/versions/v2/model_ready/wind_forecasting/{train,val,test}.parquet` (`provisional`)
- `renewable_forecasting`: `data/versions/v2/model_ready/renewable_forecasting/{train,val,test}.parquet` (`provisional`)

## 3. Key Schema & Feature Changes
- **Excluded from v2 `1h_ahead` predictive features:** Same-timestamp observed weather (`temperature_2m_c`, `solar_irradiance_wh_m2`, `wind_speed_10m_ms`, `cooling_degree_c`, `pv_cell_temp_c`, etc.) and version/provenance metadata (`dataset_version`, `weather_spatial_scope`, `is_proxy_weather`, `segment_id`, `gap_flag`).
- **Added causal weather features:** `temperature_2m_lag_1h`, `solar_irradiance_lag_1h`, `wind_speed_10m_lag_1h` (and existing `irradiance_lag_1h`, `wind_speed_lag_1h`).
- **Battery (`anomaly_detection`):** `soc_lag_1`, `load_lag_1`, `pv_lag_1`, and `net_load_rolling_12` are `NULL` across missing-day boundaries (`0` cross-gap leaks); `degradation_cycle_equiv` uses `1/60 hr` integration.

## 4. Recommended v1 vs. v2 Experimental Protocol
1. Do **not** compare v1 nowcast-mode metrics directly against v2 `1h_ahead` causal metrics as if they used the same feature set.
2. Evaluate v1 and v2 on identical chronological test windows (`2024-11-28 01:00:00`..`2025-06-24 23:00:00` for hourly tasks; `2019-10-31 18:00:00`..`2019-12-22 23:59:00` for `anomaly_detection`) and report both feature sets separately.
3. For `anomaly_detection`, handle `NULL` lag values at segment boundaries cleanly (e.g., indicator or tree-native missingness, or drop `gap_flag == 1` boundary rows).
