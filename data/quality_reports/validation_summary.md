# GridGuard Pandera Data Contract Validation Report

- **Generated At**: `2026-11-27T11:17:58Z`
- **Tables Validated**: `348`
- **Contracts Passed**: `345`
- **Contracts Failed (Issues Surfaced for Milestone 5 Cleaning)**: `3`
- **SimBench Referential Integrity Failures**: `0` / `13` checks

## Failed Tables Summary
- `data/raw/demand/Electricity Demand, Solar and Wind Generation Data/Electricity Demand, Solar and Wind Generation Data/January 2024- June 2025.xlsx::Report` (`demand.nldc_report@v1.0.0`): Demand (MW) -> numeric_parseable (2); Timestamp -> valid_non_empty_timestamp (6); Total Generation (MW) -> numeric_parseable (2)
- `data/raw/india/battery_reference/03.March/20190313.csv` (`battery.daily_log@v1.0.0`): battery.daily_log -> column_in_dataframe (1)
- `data/raw/india/weather/telangana.csv` (`weather.telangana@v1.0.0`): surface_solar_radiation_downwards_min -> range[0.0, 100000000.0] (4381)