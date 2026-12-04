# Scientific & Semantic Verification Report

- **Overall Status**: `WARNING` / `FAILED` (for Battery derived energy columns)
- **Reference Audit**: `sem_audit_20261130T050117Z_7a5ec2a3` (`passed_with_warnings`)

| ID | Dataset | Status | Independently Verified Evidence |
| :--- | :--- | :--- | :--- |
| `WX-01` | `india_weather_hourly` | `WARNING` (Causal, double-shifted in `lag_1h`) | Raw NASA header proves `LST` at `78.4752E` (`UTC+05:00`); `ts_ist` adds `+30 min`. Unshifted LST vs NLDC solar correlation = `0.8877`, UTC backward-asof (-30m) = `0.9199`. Because `_align_weather_v2` adds `+1h` before `add_gap_aware_lags(..., lag=1)` shifts `+1h` again, `irradiance_lag_1h` lags by ~1.5-2.5h (peaks at `14:00 IST`). |
| `WX-02` | `telangana_weather_daily` | `WARNING` | `telangana.csv` only supplies `10m_u_component_of_wind_mean` and `10m_v_component_of_wind_mean` (`wind_speed_method="vector_mean_sqrt_u2_v2"`, `[0.0183, 6.9795]` m/s). Scalar mean speed cannot be reconstructed without hourly components. |
| `GEO-01` | `demand_hourly_features` | `WARNING` | All-India demand/renewable targets paired with single-point Hyderabad (`17.36N, 78.48E`, `0.5x0.625 deg`) weather; explicitly flagged `is_proxy_weather=True`. Dedicated Telangana match (`telangana_demand_weather_daily.parquet`, `3,887` rows) has `is_proxy_weather=False`. |
| `DSL-01` | `diesel_fleet_daily` | `WARNING` | `18,504` `unflagged`, `5,633` `vendor_flagged_S`, `579` `vendor_flagged_PS`, `13` `vendor_flagged_P`; paired with static FY annual installed capacity (`annual_fiscal_year_static`). Vendor definitions of `S`/`PS`/`P` remain `NOT_VERIFIED` from upstream CHETNA docs. |
| `BAT-01` | `battery_observations` | `FAILED` (Derived energy) / `PASSED` (Power balance) | `PV - P_GRID - P_BAT - LOAD = 0` holds to `1.30e-15 kW` MAE in Gold. However, site identity is `NOT_VERIFIED`, and `ess_max_kwh` is non-null on only `255/367,200` Silver rows, making `true_delta_ess_kwh` `100%` NULL and `ess_stored_energy_kwh` `99.93%` NULL. |
| `DEM-01` | `india_demand_hourly` | `WARNING` | Continuous `33,432` hours (`2021-09-01` to `2025-06-24`, `0` gaps), mean shifts `172,257` MW (pre-2024) -> `194,010` MW (post-2024); plus raw NLDC nighttime solar anomalies (`15,809` MW @ `02:30` in `June 2023.xlsx`). |
