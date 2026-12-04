# Feature Engineering Verification Report

- **Status**: `FAILED` (Battery derived energy features `true_delta_ess_kwh` & `remaining_energy_kwh`) / `PASSED` (Demand, Solar, Wind, Cyclic, Gap-aware lags)

## Independent Formula Recalculation (`v3` Features)
- **Demand Hourly (`demand_hourly_features.parquet`, 33,432 rows)**:
  - `lag_1h` max error vs causal `shift(1)`: `0.0`
  - `rolling_24h_mean_24` max error: `0.0`
  - `cooling_degree_c` (`max(0, T - 24)`) max error: `0.0`
  - `sin_hour` max error: `0.0`
  - Contiguity: `0` hourly gaps, `0` duplicate timestamps.
- **Solar & Wind (`solar_features.parquet`, `wind_features.parquet`, 33,432 rows)**:
  - NOCT cell temperature `pv_cell_temp_c` max error: `0.0`
  - `wind_speed_sq` max error: `0.0`, `wind_speed_cube` max error: `0.0`
- **Battery (`battery_features.parquet`, 367,200 rows)**:
  - Gap transitions (`dt != 60s`): `30`, cross-gap leaks (`soc_lag_1`, `load_lag_1`, `pv_lag_1`, `net_load_rolling_12`): **`0` across all 4 columns**.
  - `net_microgrid_kw` (`load - pv`) max error: `0.0`
  - `remaining_energy_kwh` matches non-null rows (`0.0` error), **HOWEVER** `366,945/367,200` rows are `NaN` in `features/` due to missing `ess_max_kwh` forward-fill in Silver, and **`true_delta_ess_kwh` is `100%` `NaN` (`367,200/367,200`)** before `model_prep` median-fills it with `0.0`!
- **Model-Prep Inline Formula Note**: For `renewable_forecasting`, `model_prep.py:193-195` uses raw `.shift(1)` / `.rolling(24, min_periods=1)` rather than `add_gap_aware_lags` (currently benign because `india_renewable_observations_hourly` has `0` hourly gaps, but would leak if future versions have gaps).
