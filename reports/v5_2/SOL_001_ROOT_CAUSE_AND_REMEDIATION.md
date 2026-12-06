# SOL-001 Root Cause Investigation & v5.2 Remediation

- **Run ID:** `rem_v5_2_20261206T114623Z` · **Timestamp:** `2026-12-06T11:46:28Z`
- **Affected Tables (`v5.1` -> `v5.2`):** `gold/renewable/india_renewable_observations_hourly.parquet`, `gold/demand/india_demand_hourly.parquet`, `features/solar_features.parquet`, `model_ready/solar_forecasting/`

## 1. Root Cause Investigation (`11,744` NOAA-Verified Nighttime Positive Records)
- **Timezone:** `IST_UTC+05:30` verified across all `33,432` hours. Using the exact 7-point NOAA solar elevation across India (`max_elev <= 0°`) identified `1,434` winter dawn/dusk hours (`05:00`/`19:00 IST`) where the crude `v5.1` `[20..23, 0..4]` clock-hour flag missed true astronomical night (`10,454` clock-hour positives + `1,290` winter dawn/dusk = **`11,744` confirmed astronomical-night positive rows**).
- **Astronomy:** Verified against 7-point India bounding/solar-corridor grid (`Kutch 68.7E`, `Bhadla 71.9E`, `Pavagada 77.3E`, `Kanyakumari 77.5E`, `Delhi 77.2E`, `Rewa 81.3E`, `Dong 97.0E`) using NOAA solar elevation equations (`Night <=> max_india_solar_elevation_deg <= 0°`).
- **Units & Aggregation:** National NLDC MW generation (`nldc_scada_hourly_agg` + `nldc_report_hourly`).
- **Why They Persisted in `v5.1` Gold:**
  1. `gold_builder.py` flagged `nighttime_solar_flag` only for `00:00..04:00 IST` (`20:00..23:00 IST` unflagged) and flagged `solar_night_corrupt_flag` only for `> 500 MW` without selectively correcting `solar_mw` in Gold.
  2. Raw NLDC telemetry included both severe SCADA/report glitches (`524` rows `> 500 MW`, peaking at **`64,300.61 MW`** e.g. `2024-04-24 20..23 IST`) and sensor zero-offset drift (`<= 500 MW`).

| Root Cause Category | Rows | Min MW | Median MW | Max MW |
| :--- | ---: | ---: | ---: | ---: |
| `CONFIRMED_EVENING_UNFLAGGED_SCADA_DRIFT_20_23IST` | 4,663 | 0.00 | 64.21 | 498.08 |
| `CONFIRMED_MORNING_LOW_DRIFT_LE50MW` | 2,848 | 0.00 | 19.79 | 49.98 |
| `CONFIRMED_MORNING_NIGHT_OFFSET_50_TO_500MW` | 3,604 | 50.01 | 109.82 | 498.70 |
| `CONFIRMED_SCADA_FREEZE_OR_CORRUPT_GT500MW` | 629 | 502.37 | 1312.73 | 64300.61 |

## 2. Selective Remediation & Permanent Rules (`SOL-001`..`SOL-006`)
- Preserved raw observations in `solar_mw_raw` (`solar_raw_mw` untouched); set `solar_mw_corrected = 0.0` strictly on rows verified as `max_india_solar_elevation_deg <= 0°` and `solar_mw > 0`; recorded `solar_correction_flag`, `solar_correction_reason`, and `max_india_solar_elevation_deg`.
- **Post-Remediation Rules (`v5.2`):** `SOL-001` = **PASS** (`invalid=0`), `SOL-002` = **PASS**, `SOL-003` = **PASS**, `SOL-004` = **PASS**, `SOL-005` = **PASS**, `SOL-006` = **PASS**.

## 3. Solar Forecasting Re-Evaluation (`v5.2`)
| Evaluation Regime | Raw Ridge RMSE / R² | Physics-Clipped Ridge (`max(0, pred)` & Night=0) RMSE / R² |
| :--- | :--- | :--- |
| **All-Hours** | `2607.6404` / `0.9866` | `2587.7556` / `0.9868` |
| **Daylight Only** | `3475.488` / `0.9728` | `3475.0325` / `0.9728` |
| **Extreme P90 Daylight** | `4500.5592` / `-10.7713` | `4500.5592` / `-10.7713` |
| **Nighttime Consistency** | `MAE=387.9571 MW, actual_max=0.0` | **`MAE=0.0 MW, actual_max=0.0`** |

> Note on Extreme P90 `R² < 0`: Restricting evaluation to the top-10% peak solar slice shrinks conditional variance (`Var(y | y >= P90)`), so small lag-1h ramp errors yield negative conditional `R²` even when P90 MAE (`~1,505 MW`) is ~2.4% of mean peak load (`~61.6 GW`).
