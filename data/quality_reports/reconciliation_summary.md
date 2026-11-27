# GridGuard Reconciliation Report (Milestone 8 — Stage 11)

- **Generated At**: `2026-11-27T11:32:09Z`
- **Total Checks**: `12` (`passed`: `10`, `uncertain`: `2`, `failed`: `0`)

| Check ID | Domain | Status | Explanation |
| --- | --- | --- | --- |
| `demand_energy_vs_peak_load_factor` | `demand` | **passed** | Checks that daily all-India energy met (MU * 1000 MWh) does not exceed 24h * peak MW. |
| `demand_state_sum_vs_total` | `demand` | **uncertain** | Compares sum of individual state/UT/utility columns against the reported Total column (minor rounding/coverage differences noted). |
| `nldc_solar_vs_all_ind_solar` | `generation` | **uncertain** | NLDC Sheet1 includes both 'ALL_IND_SOLAR|P' (SCADA raw tag, sometimes slightly negative at night) and clipped/adjusted 'Solar'. |
| `diesel_daily_vs_inventory_annual` | `diesel` | **passed** | Reconciles daily aggregated diesel generation (GWh) against annual CHETNA inventory net_generation_mu (1 MU = 1 GWh). |
| `weather_telangana_vs_nasa_hourly` | `weather` | **passed** | Cross-checks state-level ERA5 Telangana temperature/wind against Hyderabad NASA/POWER hourly observations. |
| `diesel_fuel_curve_monotonicity` | `equipment` | **passed** | Ensures fuel consumption (L/hr) increases smoothly with generator loading (%). |
| `battery_soc_capacity_and_power_balance` | `battery` | **passed** | Verifies physical SOC [0,100]% and positive ESS capacity across consolidated battery observations. |
| `simbench_load_profile_mapping` | `simbench` | **passed** | Confirms every referenced profile in Load exists as a column in LoadProfile. |
| `simbench_res_profile_mapping` | `simbench` | **passed** | Confirms every referenced profile in RES exists as a column in RESProfile. |
| `simbench_powerplant_profile_mapping` | `simbench` | **passed** | Confirms every referenced profile in PowerPlant exists as a column in PowerPlantProfile. |
| `simbench_storage_profile_mapping` | `simbench` | **passed** | Confirms every referenced profile in Storage exists as a column in StorageProfile. |
| `simbench_profile_time_alignment` | `simbench` | **passed** | Verifies all SimBench time-series profile tables cover the exact same timestamps and interval count. |