# Source Dataset Verification Report

- **Status**: `WARNING` (320 raw/reference files readable; historical raw anomalies documented)
- **Inventory**: 317 `data/raw/` + 3 `data/reference/` = **320 files** (1.1573 GB)
- **Formats**: CSV=288, XLSX=29, XLS=1, PDF=2
- **Zero-byte / Corrupt Files**: `0` zero-byte files; `0` corrupt Parquet files across Bronze (`348`), Cleaned (`348`), v3 Silver (`34`), v3 Gold (`12`), v3 Features (`6`), v3 Model-Ready (`15`)

## Dataset-Specific Empirical Findings
1. **Electricity Demand**: Daily POSOCO CSV (`daily_demand.parquet`) contains `3,912` Silver rows (`3,900` distinct dates -> `12` duplicate rows resolved in Gold `india_demand_daily.parquet` to `3,888` rows); `9,724` unreported state/UT cells left non-imputed (`entity_coverage_pct = 93.46%`); Gold `telangana_energy_mu` has `412` NULL dates out of `3,888`.
2. **Solar Generation (NLDC)**: `4,075,224` raw/Silver intervals contain `305,929` negative `solar_nldc_mw` (`ALL_IND_SOLAR|P`, min `-1887.31` MW) and `499` negative `solar_mw` (`-69.76` MW). Separately, frozen/shifted raw nighttime positive values (`1,823` MW at `01:00` in `December 2021.xlsx`; `15,809` MW at `02:30` in `June 2023.xlsx`; up to `64,300` MW in 2025) exist in raw workbooks (`NOT_VERIFIED` upstream vendor cause).
3. **Wind Generation**: Hourly NLDC `wind_mw` non-null across `33,432` Gold hours (`0` missing). Era5 Telangana `telangana.csv` spans `1979-01-01` to `2024-04-27` (`16,554` days) with vector-mean `(u, v)` components (`wind_speed_method="vector_mean_sqrt_u2_v2"`).
4. **Weather (NASA POWER)**: Raw CSV header explicitly states `"Dates ... in LST"` at `Lat 17.3617, Lon 78.4752` (`-999` missing sentinel); normalized cleanly in v3 Silver (`NASA_LST_78E` -> `ts_utc`/`ts_ist`).
5. **Battery Reference (`battery_observations.parquet`)**: `367,200` 1-min rows (`2019-02-13` to `2019-12-22`), `30` calendar gaps (`86460s..777660s`), SOC `[0.0, 100.0]%`. **DEFECT FOUND**: Raw CSVs populate `ESS_MAX=30.72` only on row 0 of each of the `255` daily files (`255/367,200` non-null in Silver), causing `true_delta_ess_kwh` to be `100%` NULL (`0/367,200`) and `ess_stored_energy_kwh` `99.93%` NULL.
6. **Diesel (`CHETNA`)**: `24,729` Gold `THER (DG)` daily rows (`18,504` unflagged, `5,633` `S`, `579` `PS`, `13` `P`) paired with static FY annual inventory (`10,704` inventory rows across `532` plants, `8` fiscal years; `installed_capacity_mw` `[12.0, 4840.0]`, `emission_factor_ton_mwh` `[0.0, 6.26]`).
