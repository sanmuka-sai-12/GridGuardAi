# Bronze, Silver & Gold Transformation Verification

- **Status**: `FAILED` (for v3 Battery derived energy columns due to missing Silver `ess_max_kwh` ffill); `PASSED` (for Demand, Weather, Renewable, Diesel, SimBench schemas & keys)
- **Gold Key Validation (`int_audit_20261130T050119Z_79cdaec4`)**: `12/12` Gold Parquet tables pass unique & non-null primary keys.

## Independent End-to-End Sample Traces
### Trace A: Daily Demand (`date = 2024-01-01`)
- **Raw CSV**: `Total = 4101.1` MU, `Telangana = 223.1` MU
- **Bronze**: `['2024-01-01', '4101.1', '223.1']`
- **Cleaned**: `['2024-01-01', '4101.1', '223.1']`
- **Silver (`daily_demand.parquet`)**: `['2024-01-01', '4101.1', '4101100.0000000005', '223.1']` (`total_mwh = 4,101,100.0` MWh verified `Total * 1000`)
- **Gold (`india_demand_daily.parquet`)**: `['2024-01-01', '4101.1', '4101100.0000000005', '223.1', '217822.0']` (includes `peak_demand_mw = 217,822.0` MW)
- **Features (`demand_daily_features.parquet`)**: `['2024-01-01', '4101.1', '0.7844899352070346', '217822.0']` (`load_factor = 4,101,100 / (217,822 * 24) = 0.78449` verified exact)

### Trace B: Hourly Solar & Demand (`timestamp_hour = 2024-06-15 12:00:00`)
- **Silver NLDC (`nldc_generation_hourly.parquet`)**: `['1', '230215.69', '47643.35', '47643.35', '15110.66']`
- **Gold (`india_demand_hourly.parquet`)**: `['2024-06-15 12:00:00', '230215.69', '47643.35', '47643.35', '47643.35', '15110.66']` (`demand_mw = 230,215.69`, `solar_raw_mw = solar_clean_mw = solar_mw = 47,643.35`, `wind_mw = 15,110.66`)
- **Features (`solar_features.parquet`)**: `['2024-06-15 12:00:00', '47643.35', '818.17', '698.75', '47935.69']` (`solar_irradiance_wh_m2 = 818.17`, `irradiance_lag_1h = 698.75`, `solar_lag_1h = 47,935.69`)

## Layer Defect Identified
- **Battery Silver (`silver_builder.py:280-304`)**: `ess_max_kwh` is non-null on only `255` rows (row 0 of each CSV), leaving `366,945` Silver rows `NaN`, propagating `366,945` `NaN`s to `ess_stored_energy_kwh`, Gold `available_charge_kwh`/`available_discharge_kwh`, Feature `remaining_energy_kwh`, and `367,200` `NaN`s (`100%`) to `true_delta_ess_kwh`.
