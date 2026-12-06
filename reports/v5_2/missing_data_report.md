# Intelligent Missing-Data Report (Release A — Improvement 4)

- **Generated:** `2026-12-06T11:46:31Z`
- **Reference Version:** `v5.2`
- **Status:** **PASS** (`397` missing signals classified, `16` outage/structural signals protected against silent zero-fill)

## Temporal Continuity Summary
| Table | Timestamp Col | Cadence (s) | Gap Events | Max Gap (h) | Status |
| :--- | :--- | ---: | ---: | ---: | :--- |
| `gold/demand/india_demand_hourly.parquet` | `timestamp_hour` | 3600 | 0 | 1.0 | **CONTINUOUS** |
| `gold/grid/grid_sentinel_scada_15min.parquet` | `timestamp` | 900 | 22 | 48.25 | **HAS_GAPS** |
| `gold/battery/battery_operations.parquet` | `timestamp` | 60 | 30 | 216.02 | **HAS_GAPS** |
| `gold/substation/godishala_substation_hourly.parquet` | `timestamp` | 3600 | 0 | 1.0 | **CONTINUOUS** |
| `gold/smart_meter/ceew_hourly.parquet` | `timestamp` | 3600 | 5 | 73.0 | **HAS_GAPS** |

## Classified Missing & Outage Signals (Top 25 by Missing %)
| Layer | Table | Column / Signal | Category | Missing % | Count | Policy |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| `gold` | `gold/battery/zenodo_nasa_rw_clean.parquet` | `quality_flag` | `SPARSE_EVENT_FLAG_COLUMN` | 100.00% | 141,455 | `SPARSE_EVENT_INDICATOR_KEEP_FLAG` |
| `gold` | `gold/battery/zenodo_nasa_rw_clean.parquet` | `outlier_flag` | `SPARSE_EVENT_FLAG_COLUMN` | 100.00% | 141,455 | `SPARSE_EVENT_INDICATOR_KEEP_FLAG` |
| `gold` | `gold/substation/godishala_substation_hourly.parquet` | `frequency_hz` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 100.00% | 8,760 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `silver` | `silver/india/substation_load/godishala_33_11kv_hourly.parquet` | `frequency_hz` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 100.00% | 8,760 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study1_daily.parquet` | `quality_flag` | `SPARSE_EVENT_FLAG_COLUMN` | 100.00% | 2,815 | `SPARSE_EVENT_INDICATOR_KEEP_FLAG` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study1_daily.parquet` | `outlier_flag` | `SPARSE_EVENT_FLAG_COLUMN` | 100.00% | 2,815 | `SPARSE_EVENT_INDICATOR_KEEP_FLAG` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study1_hourly.parquet` | `quality_flag` | `SPARSE_EVENT_FLAG_COLUMN` | 100.00% | 46,728 | `SPARSE_EVENT_INDICATOR_KEEP_FLAG` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study1_hourly.parquet` | `outlier_flag` | `SPARSE_EVENT_FLAG_COLUMN` | 100.00% | 46,728 | `SPARSE_EVENT_INDICATOR_KEEP_FLAG` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study3_states.parquet` | `quality_flag` | `SPARSE_EVENT_FLAG_COLUMN` | 100.00% | 104,703 | `SPARSE_EVENT_INDICATOR_KEEP_FLAG` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study3_states.parquet` | `outlier_flag` | `SPARSE_EVENT_FLAG_COLUMN` | 100.00% | 104,703 | `SPARSE_EVENT_INDICATOR_KEEP_FLAG` |
| `gold` | `gold/battery/battery_operations.parquet` | `depth_of_discharge_pct` | `SENSOR_OR_REPORTING_GAP` | 99.93% | 366,945 | `MASK_OR_BOUNDED_INTERPOLATION_NO_FFILL_LEAK` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study1_daily.parquet` | `wind_gen_er_mu` | `STRUCTURAL_REGIONAL_UNREPORTED` | 99.89% | 2,812 | `DO_NOT_IMPUTE_EXCLUDE_FROM_REGION_SUM` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study1_daily.parquet` | `wind_gen_ner_mu` | `STRUCTURAL_REGIONAL_UNREPORTED` | 99.89% | 2,812 | `DO_NOT_IMPUTE_EXCLUDE_FROM_REGION_SUM` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study1_hourly.parquet` | `wind_gen_er_mu` | `STRUCTURAL_REGIONAL_UNREPORTED` | 99.85% | 46,656 | `DO_NOT_IMPUTE_EXCLUDE_FROM_REGION_SUM` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study1_hourly.parquet` | `wind_gen_ner_mu` | `STRUCTURAL_REGIONAL_UNREPORTED` | 99.85% | 46,656 | `DO_NOT_IMPUTE_EXCLUDE_FROM_REGION_SUM` |
| `silver` | `silver/india/grid_sentinel/grid_sentinel_study3_states.parquet` | `max_ace_mw` | `STRUCTURAL_REGIONAL_UNREPORTED` | 99.80% | 104,498 | `DO_NOT_IMPUTE_EXCLUDE_FROM_REGION_SUM` |
| `gold` | `gold/substation/godishala_substation_hourly.parquet` | `f1_load_kw` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 99.71% | 8,735 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `silver` | `silver/india/substation_load/godishala_33_11kv_hourly.parquet` | `f1_load_kw` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 99.71% | 8,735 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `gold` | `gold/substation/godishala_substation_hourly.parquet` | `f4_load_kw` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 99.47% | 8,714 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `silver` | `silver/india/substation_load/godishala_33_11kv_hourly.parquet` | `f4_load_kw` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 99.47% | 8,714 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `silver` | `silver/india/substation_load/godishala_33_11kv_hourly.parquet` | `substation_shutdown` | `SENSOR_OR_REPORTING_GAP` | 99.25% | 8,694 | `MASK_OR_BOUNDED_INTERPOLATION_NO_FFILL_LEAK` |
| `gold` | `gold/substation/godishala_substation_hourly.parquet` | `f2_load_kw` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 99.19% | 8,689 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `silver` | `silver/india/substation_load/godishala_33_11kv_hourly.parquet` | `f2_load_kw` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 99.19% | 8,689 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `gold` | `gold/substation/godishala_substation_hourly.parquet` | `f3_load_kw` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 98.89% | 8,663 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
| `silver` | `silver/india/substation_load/godishala_33_11kv_hourly.parquet` | `f3_load_kw` | `UNPOPULATED_OR_SPARSE_FEEDER_CHANNEL` | 98.89% | 8,663 | `USE_POPULATED_MASK_NEVER_ZERO_FILL` |
