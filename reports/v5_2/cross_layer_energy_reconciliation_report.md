# Cross-Layer Energy Reconciliation Report (Release A — Improvement 5)

- **Generated:** `2026-12-06T11:46:33Z`
- **Reference Version:** `v5.2`
- **Overall Status:** **PASS** (`PASS=33`, `WARNING=0`, `FAIL=0`)

| Check ID | Scope | Metric | Status |
| :--- | :--- | :--- | :--- |
| `REC-ROW-001` | `discovery_to_bronze` | source_files=462, bronze_records=494, failed=0 | **PASS** |
| `REC-ROW-002` | `godishala_33_11kv_hourly_to_godishala_substation_hourly` | silver_rows=8,760, gold_rows=8,760, diff=0 | **PASS** |
| `REC-ROW-003` | `grid_sentinel_scada_clean_to_grid_sentinel_scada_15min` | silver_rows=70,044, gold_rows=70,044, diff=0 | **PASS** |
| `REC-ROW-004` | `grid_sentinel_hourly_clean_to_india_grid_hourly` | silver_rows=46,728, gold_rows=46,728, diff=0 | **PASS** |
| `REC-ROW-MR-DEMAND_FOREC` | `model_ready/demand_forecasting` | train+val+test=33,363, reported_total=33,363 | **PASS** |
| `REC-ROW-MR-SOLAR_FORECA` | `model_ready/solar_forecasting` | train+val+test=33,250, reported_total=33,250 | **PASS** |
| `REC-ROW-MR-WIND_FORECAS` | `model_ready/wind_forecasting` | train+val+test=33,101, reported_total=33,101 | **PASS** |
| `REC-ROW-MR-RENEWABLE_FO` | `model_ready/renewable_forecasting` | train+val+test=32,410, reported_total=32,410 | **PASS** |
| `REC-ROW-MR-ANOMALY_DETE` | `model_ready/anomaly_detection` | train+val+test=367,200, reported_total=367,200 | **PASS** |
| `REC-ROW-MR-GRID_SENTINE` | `model_ready/grid_sentinel_demand_forecasting` | train+val+test=46,727, reported_total=46,727 | **PASS** |
| `REC-ROW-MR-GODISHALA_FE` | `model_ready/godishala_feeder_substation_forecasting` | train+val+test=8,759, reported_total=8,759 | **PASS** |
| `REC-ROW-MR-NASA_BATTERY` | `model_ready/nasa_battery_soh_cell_grouped` | train+val+test=141,455, reported_total=141,455 | **PASS** |
| `REC-ENG-001` | `ceew_silver_to_gold_15min_and_hourly` | silver_kwh=365,313.45, gold_15m_kwh=365,313.45 (diff=0.0000%), gold_hr_kwh=365,313.45 (diff=0.0000%) | **PASS** |
| `REC-ENG-002` | `godishala_silver_to_gold_mwh` | silver_mwh=18,658.68, gold_mwh=18,658.68, abs_diff=0.0000 | **PASS** |
| `REC-ENG-003` | `nldc_demand_vs_renewable_gold_mu` | solar_mu_diff=0.0000, wind_mu_diff=0.0000 | **PASS** |
| `REC-ENG-004` | `grid_sentinel_15min_integral_mu` | silver_mu=3,533,283.66, gold_mu=3,533,283.66, diff=0.0000 | **PASS** |
| `REC-ENG-005` | `posoco_vs_grid_sentinel_overlap` | pairs=2668, median_abs_rel_diff_pct=0.000%, within_10pct=2602/2668 | **PASS** |
| `REC-TZ-001` | `weather_external_utc_ist_offset` | offset_mismatches_neq_19800s=0 | **PASS** |
| `REC-TZ-002` | `nasa_power_utc_ist_offset` | tz_aware_instant_mismatches_gt_1s=0 | **PASS** |
| `REC-TZ-SPLIT-ANOMALY_DE` | `model_ready/anomaly_detection` | train_max=2019-09-17 11:58:00, val=[2019-09-17 11:59:00..2019-10-31 17:59:00], test_min=2019-10-31 18:00:00 | **PASS** |
| `REC-TZ-SPLIT-DEMAND_FOR` | `model_ready/demand_forecasting` | train_max=2024-05-02 12:00:00, val=[2024-05-02 13:00:00..2024-11-27 04:00:00], test_min=2024-11-27 05:00:00 | **PASS** |
| `REC-TZ-SPLIT-GODISHALA_` | `model_ready/godishala_feeder_substation_forecasting` | train_max=2021-09-13 12:00:00, val=[2021-09-13 13:00:00..2021-11-07 06:00:00], test_min=2021-11-07 07:00:00 | **PASS** |
| `REC-TZ-SPLIT-GRID_SENTI` | `model_ready/grid_sentinel_demand_forecasting` | train_max=2022-09-24 20:00:00, val=[2022-09-24 21:00:00..2023-07-13 21:00:00], test_min=2023-07-13 22:00:00 | **PASS** |
| `REC-TZ-SPLIT-RENEWABLE_` | `model_ready/renewable_forecasting` | train_max=2024-04-22 18:00:00, val=[2024-04-22 19:00:00..2024-11-23 15:00:00], test_min=2024-11-23 16:00:00 | **PASS** |
| `REC-TZ-SPLIT-SOLAR_FORE` | `model_ready/solar_forecasting` | train_max=2024-04-30 19:00:00, val=[2024-04-30 20:00:00..2024-11-25 08:00:00], test_min=2024-11-25 09:00:00 | **PASS** |
| `REC-TZ-SPLIT-WIND_FOREC` | `model_ready/wind_forecasting` | train_max=2024-04-27 04:00:00, val=[2024-04-27 05:00:00..2024-11-28 19:00:00], test_min=2024-11-28 20:00:00 | **PASS** |
| `REC-UNT-001` | `india_demand_daily_mu_to_mwh` | mismatches_gt_0.01_mwh=0 | **PASS** |
| `REC-UNT-002` | `open_meteo_era5_kmh_to_ms` | mismatches_gt_0.05_ms=0 | **PASS** |
| `REC-UNT-003` | `godishala_degF_to_degC` | mismatches_gt_0.1_C=0 | **PASS** |
| `REC-UNT-004` | `diesel_fleet_gwh_to_mwh` | mismatches_gt_0.01_mwh=0 | **PASS** |
| `REC-AST-001` | `ceew_smart_meter_cities` | silver_cities=['Bareilly', 'Mathura'], gold_cities=['Bareilly', 'Mathura'] | **PASS** |
| `REC-AST-003` | `simbench_subnets` | silver_subnets=1159, gold_subnets=1159 | **PASS** |
| `REC-AST-004` | `weather_external_cities` | silver_cities=4, gold_cities=5 | **PASS** |
