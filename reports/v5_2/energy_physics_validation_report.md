# Energy Physics Validation Report (Release A — Improvement 3)

- **Generated:** `2026-12-06T11:46:31Z`
- **Reference Version:** `v5.2`
- **Overall Status:** **WARNING**
- **Rules Executed:** `27` (`PASS=19`, `VALID_EVENT=4`, `SUSPICIOUS=4`, `INVALID=0`)

| Rule ID | Domain | Table | Classification | Checked Rows | Invalid | Suspicious | Valid Events | Bound Source |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| `DEM-001` | `demand` | `gold/demand/india_demand_hourly.parquet` | **VALID_EVENT** | 33,432 | 0 | 39 | 23 | Physical non-negativity + NLDC SCADA telemetry flags |
| `DEM-002` | `demand` | `gold/demand/india_demand_daily.parquet` | **PASS** | 3,888 | 0 | 0 | 0 | Energy-to-peak physical identity (avg power <= peak power) |
| `DEM-003` | `demand` | `gold/substation/godishala_substation_hourly.parquet` | **PASS** | 8,760 | 0 | 0 | 0 | 3-phase AC electrical power law + Godishala 33/11kV shutdown logs |
| `DEM-004` | `demand` | `gold/smart_meter/ceew_hourly.parquet` | **VALID_EVENT** | 36,912 | 0 | 0 | 28,756 | Meter register monotonicity & CEEW zero-voltage outage flag |
| `SOL-001` | `solar` | `gold/renewable/india_renewable_observations_hourly.parquet` | **PASS** | 33,432 | 0 | 0 | 13,971 | 7-point India NOAA astronomical elevation model (68.7E..97.0E, 8.1N..28.6N) |
| `SOL-002` | `solar` | `gold/renewable/india_renewable_observations_hourly.parquet` | **PASS** | 33,432 | 0 | 0 | 0 | MNRE Oct-2022 state capacity (60768.9 MW * 1.35) |
| `SOL-003` | `solar` | `gold/renewable/india_renewable_observations_hourly.parquet` | **PASS** | 33,432 | 0 | 0 | 0 | Physical non-negativity of PV inverter output |
| `SOL-004` | `solar` | `gold/renewable/india_renewable_observations_hourly.parquet` | **PASS** | 33,432 | 0 | 0 | 0 | Canonical hourly IST time-series index invariant |
| `SOL-005` | `solar` | `gold/renewable/india_renewable_observations_hourly.parquet` | **PASS** | 33,432 | 0 | 0 | 0 | Cross-table MW canonical equality |
| `SOL-006` | `solar` | `gold/renewable/india_renewable_observations_hourly.parquet` | **PASS** | 33,432 | 0 | 0 | 0 | 7-point India bounding grid astronomical twilight verification |
| `SOL-003-MOD` | `solar` | `gold/renewable/india_renewable_modeled_hourly.parquet` | **PASS** | 51,696 | 0 | 0 | 0 | Solar constant (1361 W/m2) & modeled 100kW PV nameplate rating |
| `WND-001` | `wind` | `silver/equipment/wind_turbine_power_curves.parquet` | **PASS** | 50 | 0 | 0 | 0 | Betz aerodynamic limit & Silver equipment power curve |
| `WND-002` | `wind` | `gold/renewable/india_renewable_modeled_hourly.parquet` | **PASS** | 51,696 | 0 | 0 | 0 | Wind turbine rated bounds (3400kW / 85kW; curve ref max=3370.1kW) |
| `WND-003` | `wind` | `gold/renewable/india_renewable_observations_hourly.parquet` | **SUSPICIOUS** | 33,432 | 0 | 282 | 0 | Physical non-negativity + NLDC SCADA freeze flags |
| `BAT-001` | `battery` | `gold/battery/battery_operations.parquet` | **VALID_EVENT** | 367,200 | 0 | 0 | 30 | Battery energy storage identity + published ess_max_kwh column |
| `BAT-002` | `battery` | `gold/battery/zenodo_nasa_rw_clean.parquet` | **PASS** | 141,455 | 0 | 0 | 0 | NASA Random Walk cell initial_capacity_ah reference |
| `DSL-001` | `diesel` | `gold/diesel/diesel_generator_50hz_parameters.parquet` | **PASS** | 8 | 0 | 0 | 0 | Manufacturer 50Hz datasheet parameters |
| `DSL-002` | `diesel` | `gold/diesel/diesel_fleet_daily.parquet` | **SUSPICIOUS** | 24,729 | 0 | 6,225 | 0 | Daily capacity-energy ceiling (24h * rated MW) + CHETNA vendor flags |
| `WTH-001` | `weather` | `gold/weather/india_weather_external_hourly.parquet` | **PASS** | 526,008 | 0 | 0 | 0 | quality_rules/weather_external.yaml + atmospheric saturation physics |
| `WTH-002` | `weather` | `gold/weather/india_weather_hourly.parquet` | **PASS** | 51,696 | 0 | 0 | 0 | NASA POWER MERRA-2 physical limits & atmospheric constant |
| `GRD-001` | `grid` | `gold/grid/grid_sentinel_scada_15min.parquet` | **VALID_EVENT** | 70,044 | 0 | 53 | 14,856 | IEGC operational band [49.90, 50.05] Hz & meter validity [45, 55] Hz |
| `GRD-002` | `grid` | `gold/grid/india_outage_daily.parquet` | **PASS** | 2,657 | 0 | 0 | 0 | CEA daily monitored generation fleet capacity |
| `GRD-003` | `grid` | `silver/simbench/Node.parquet` | **PASS** | 105,814 | 0 | 0 | 0 | SimBench benchmark bus parameters |
| `GRD-004` | `grid` | `silver/india/distribution_network/dist_752_sample_outputs.parquet` | **PASS** | 752 | 0 | 0 | 0 | IEEE/Dist-752 nodal voltage bounds |
| `BAL-001` | `power_balance` | `gold/grid/grid_sentinel_scada_15min.parquet` | **SUSPICIOUS** | 70,044 | 0 | 2,589 | 0 | Kirchhoff active power conservation across national SCADA fleet |
| `BAL-002` | `power_balance` | `gold/grid/india_grid_hourly.parquet` | **PASS** | 46,728 | 0 | 0 | 0 | Grid-India 5-region aggregation identity |
| `BAL-003` | `power_balance` | `gold/battery/battery_operations.parquet` | **SUSPICIOUS** | 367,200 | 0 | 106,250 | 0 | Microgrid bus active power conservation law |
