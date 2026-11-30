# GridGuardAI Dataset Corrections Changelog (v1 -> v2)

## 1. Immutable v1 Baseline Freeze
- **Change:** Froze SHA-256 hashes, file sizes, row counts, schema fingerprints, and split boundaries of all 66 existing v1 Silver/Gold/Feature/Model-Ready artifacts in `metadata/versions/v1_manifest.json`.
- **Verification:** `python -m data_platform.versioning --verify-v1` and `test_phase4_1_versioning.py`.

## 2. Isolated v2 Versioning Architecture
- **Change:** Added `dataset_version` parameter to `load_pipeline_config()`, `run_full_pipeline()`, `run_milestone6_7()`, `run_milestone9()`, `run_milestone10()`, and `--dataset-version` CLI flag. `v2` writes exclusively to `data/versions/v2/`, `metadata/versions/v2/`, and `logs/versions/v2/`, reading Bronze/Cleaned read-only and disabling PostgreSQL sync by default.
- **Verification:** `test_v1_v2_output_isolation`.

## 3. NASA POWER Timezone & Interval Semantics
- **Change:** Added `ts_utc`, `ts_ist`, `source_tz="NASA_LST_78E"`, and `interval_convention="interval_start_1h"` in v2 `nasa_weather_hourly.parquet` using 15-degree band `UTC+05:00` (30-min offset vs IST `UTC+05:30`).
- **ML Impact:** Prevents undocumented 30-minute solar/temperature alignment drift when joining with IST grid data.

## 4. Battery Segmentation, Stored Energy, and 1-Minute Throughput
- **Change:** Preserved `delta_ess_kwh` alias, added `ess_stored_energy_kwh = (SOC_REAL/100)*ESS_MAX`, added segment-aware `true_delta_ess_kwh`, `segment_id`, and `gap_flag`, replaced positional shifts with `add_gap_aware_lags(..., expected_freq_seconds=60)`, and corrected `throughput_kwh` from `1/15 hr` to `1/60 hr`.
- **ML Impact:** Eliminates 30 cross-gap lag leaks and 4x throughput overestimation in `battery_features` / `anomaly_detection`.

## 5. Daily Demand Duplicate Resolution
- **Change:** Deduplicated exact duplicate rows in `daily_demand` and `daily_peak`, quarantined conflicting duplicate `date` rows to `data/versions/v2/quarantine/gold_demand_daily_conflicts.parquet`, and emitted `demand_daily_duplicate_resolution.json`.
- **ML Impact:** Resolves 33 duplicate `date` primary keys in `india_demand_daily.parquet`.

## 6. Diesel Provenance & Value Origin
- **Change:** Preserved `prediction_flag`, added `value_origin` (`"unknown"` for empty flag, `"flagged_source_indicator"` for `S`/`PS`/`P`), `data_granularity`, and `capacity_granularity`.
- **ML Impact:** Prevents unverified/flagged daily rows and annual static capacities from being treated as confirmed real-time telemetry.

## 7. Geographic Compatibility & Telangana Regional Product
- **Change:** Added `weather_spatial_scope` and `is_proxy_weather` to weather-joined Gold/Feature tables, and created scope-compatible `telangana_demand_weather_daily.parquet` joining Telangana demand with Telangana ERA5 weather.

## 8. Forecast-Time Feature Availability & v2 Splits
- **Change:** Added 1h-lagged weather features (`temperature_2m_lag_1h`, `solar_irradiance_lag_1h`, `wind_speed_10m_lag_1h`), excluded same-timestamp observed weather from `1h_ahead` v2 tasks, and excluded version/provenance metadata from predictive features.
- **Note:** v2 `1h_ahead` forecasting metrics are not directly comparable to v1 nowcast-mode metrics without a common evaluation protocol.
