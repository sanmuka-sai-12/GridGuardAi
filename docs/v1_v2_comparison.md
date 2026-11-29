# GridGuardAI Dataset Comparison: v1 vs v2

## 1. Layer-Wise Summary
| Layer | v1 Files | v1 Rows | v1 Size (MB) | v2 Files | v2 Rows | v2 Size (MB) | Delta Explanation |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| Silver | 34 | 8,279,242 | 376.2 | 34 | 8,279,242 | 377.6 | Added `ts_utc`, `ts_ist`, `segment_id`, `gap_flag`, `ess_stored_energy_kwh`, `true_delta_ess_kwh`, `value_origin`, `dataset_version` |
| Gold | 11 | 584,090 | 14.1 | 12 | 587,932 | 15.9 | `-45` rows from `india_demand_daily` dedup/quarantine (`3,933 -> 3,888`); `+3,887` rows from new `telangana_demand_weather_daily.parquet` |
| Features | 6 | 472,588 | 30.7 | 6 | 472,543 | 31.0 | `-45` rows in `demand_daily_features`; added `*_lag_1h`, `weather_spatial_scope`, `is_proxy_weather`; fixed battery `60s` gaps |
| Model-Ready | 15 | 500,924 | 31.5 | 15 | 500,924 | 28.5 | Same-timestamp observed weather & provenance metadata excluded from `1h_ahead` forecasting splits |
| **Total** | **66** | **9,836,844** | **452.5** | **67** | **9,840,641** | **453.0** | v1 frozen (`66/66` hashes verified); v2 isolated under `data/versions/v2/` |

## 2. Resolved Data-Quality Issues in v2
1. **Gold Daily Demand PK (`india_demand_daily.parquet`):** `33` duplicate `date` keys resolved (`12` conflicting dates quarantined to `data/versions/v2/quarantine/gold_demand_daily_conflicts.parquet`; `3,888` unique dates, `0` duplicate PKs).
2. **Battery Cross-Gap Lag Leakage (`battery_features.parquet`):** `30` leaked `soc_lag_1` values across `dt != 60s` gaps reduced to **`0`**, and throughput corrected from `1/15 hr` to `1/60 hr`.
3. **Forecast-Time Weather Leakage:** `demand_forecasting`, `solar_forecasting`, `wind_forecasting`, and `renewable_forecasting` v2 splits exclude same-timestamp observed weather and use causal `*_lag_1h` weather features.
4. **Timezone & Provenance Metadata:** Added `ts_utc`/`ts_ist` (`NASA_LST_78E` = `UTC+05:00`), `value_origin` on Diesel, `weather_spatial_scope`/`is_proxy_weather`, and `telangana_demand_weather_daily.parquet`.

## 3. Model-Ready Split Boundaries (v2)
- **`anomaly_detection` (`battery_features`):** Train `257,039` (`2019-02-13 00:00:00`..`2019-09-17 11:58:00`), Val `55,081` (`2019-09-17 11:59:00`..`2019-10-31 17:59:00`), Test `55,080` (`2019-10-31 18:00:00`..`2019-12-22 23:59:00`).
- **`demand_forecasting`, `solar_forecasting`, `wind_forecasting`, `renewable_forecasting`:** Train `23,401` (`2021-09-01 01:00:00`..`2024-05-03 01:00:00`), Val `5,015` (`2024-05-03 02:00:00`..`2024-11-28 00:00:00`), Test `5,015` (`2024-11-28 01:00:00`..`2025-06-24 23:00:00`).

## 4. Readiness Classification & Remaining Limitations
- **`anomaly_detection`:** `validated_candidate` (cross-gap lags eliminated, `1/60 hr` throughput fixed; site identity remains unverified).
- **`demand_forecasting`, `solar_forecasting`, `wind_forecasting`, `renewable_forecasting`:** `provisional` (causal `*_lag_1h` weather enforced, but NLDC demand timezone [inferred IST] and Hyderabad-as-national-proxy remain unresolved source limitations).
- **Downstream Model Impact:** `ml_pipeline` must be pointed to `data/versions/v2/model_ready/` and retrained; v2 `1h_ahead` metrics are not directly comparable to v1 nowcast-mode metrics.
