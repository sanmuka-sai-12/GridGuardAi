# Model-Ready Dataset Verification Report

- **Status**:
  - `demand_forecasting`, `wind_forecasting`: `WARNING` (clean causal splits, zero NaN/Inf, proxy Hyderabad weather documented; ready for controlled experimental benchmarking with geographic caveat)
  - `solar_forecasting`, `renewable_forecasting`: `WARNING` (clean causal splits & verified `renewable_total_mw = solar_mw + wind_mw` exact to `0.0`, but raw NLDC nighttime solar anomalies & 1.5-2.5h weather double-shift should be reviewed first)
  - `anomaly_detection`: `FAILED` (5 zero-variance constant features due to missing `ess_max_kwh` forward-fill in Silver; 99.93% imputed `available_charge_kwh`/`available_discharge_kwh`/`remaining_energy_kwh`; synthetic statistical `outlier_flag` target)

- **Split & Preprocessing Summary**: All 5 tasks verified for zero `NaN`, zero `Inf`, zero cross-split timestamp overlap, strict `>= 1h` split boundary gap on `1h_ahead` tasks, and `train.parquet`-only median imputation & Z-score parameters.
