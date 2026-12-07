# GridGuardAI Digital Twin — Scenario & Disturbance Catalog (`DT-4`)

All built-in scenarios are defined deterministically in [scenario_engine.py](file:///d:/GridGuardAi/digital_twin/scenarios/scenario_engine.py) (`get_builtin_scenarios`) and applied through non-mutating deep copies (`apply_scenario_to_inputs`) so cached baseline ML forecasts and SimBench network definitions remain untouched across sweeps.

---

## 1. Built-In Scenario Definitions (`10` Scenarios)

| Scenario ID | Category (`scenario_type`) | Window `[start, end)` | Demand Mult | Solar Mult | Wind Mult | BESS Available | Diesel Cap Ratio | Grid Available | Outage Lines | Intended Stress Purpose |
| --- | --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | --- | --- |
| `baseline_normal` | `baseline` | `[0, 24)` | `1.00` | `1.00` | `1.00` | `True` | `1.00` | `True` | `[]` | Normal distribution operation benchmark. |
| `solar_collapse` | `renewable_shock` | `[8, 17)` | `1.00` | `0.20` | `1.00` | `True` | `1.00` | `True` | `[]` | Daytime cloudburst/eclipse cutting PV output by 80%. |
| `wind_failure` | `renewable_shock` | `[0, 24)` | `1.00` | `1.00` | `0.15` | `True` | `1.00` | `True` | `[]` | Full-day wind lull dropping wind to 15%. |
| `demand_spike` | `demand_shock` | `[10, 22)` | `1.35` | `1.00` | `1.00` | `True` | `1.00` | `True` | `[]` | Heatwave demand surge (+35%) stressing `160 kVA` transformer. |
| `line_outage` | `network_contingency` | `[0, 24)` | `1.00` | `1.00` | `1.00` | `True` | `1.00` | `True` | `["LV1.101 Line 10"]` | Radial $N-1$ feeder trip isolating `LV1.101 Bus 1` (`13.7 kW` nominal load). |
| `battery_failure` | `storage_outage` | `[0, 24)` | `1.00` | `1.00` | `1.00` | `False` | `1.00` | `True` | `[]` | Complete BESS inverter trip disabling charge/discharge. |
| `diesel_unavailable` | `generator_outage` | `[10, 22)` | `1.20` | `1.00` | `1.00` | `True` | `0.00` | `True` | `[]` | Backup `CAT C7.1` forced offline under +20% peak demand stress. |
| `diesel_limitation` | `fuel_constraint` | `[0, 24)` | `1.20` | `1.00` | `1.00` | `True` | `0.40` | `True` | `[]` | Fuel shortage capping diesel at 40% (`80.0 kW`) under +20% demand. |
| `multi_disturbance` | `compound_emergency` | `[8, 18)` | `1.30` | `0.20` | `0.50` | `False` | `0.50` | `True` | `[]` | Compound contingency: +30% demand, 80% PV loss, 50% wind loss, BESS trip, diesel 50%. |
| `grid_blackout_islanded` | `grid_outage_infeasibility_probe` | `[0, 24)` | `1.20` | `1.00` | `1.00` | `False` | `0.00` | `False` | `[]` | Upstream grid offline + BESS/diesel offline; negative test proving MILP infeasibility detection & AC non-convergence flagging. |

---

## 2. How Shocks Are Applied (`apply_scenario_to_inputs`)

1. **Demand & Forecast Band Scaling:** During `[disturbance_start_hour, disturbance_end_hour)`, `demand_kw`, `demand_p10_kw`, `demand_p90_kw`, `solar_kw`, `solar_p10_kw`, `solar_p90_kw`, and `wind_kw` are multiplied cleanly on the deep-copied `ForecastWindow`.
2. **Storage Removal (`battery_available=False`):** Clears `net_out.storage_units` on the cloned `NetworkModel`, forcing net active buffering to zero.
3. **Diesel Derating (`diesel_cap_ratio`):** Scales `rated_kw` proportionally on each `DieselAsset` (`min_load_kw = min(min_load_kw, rated_kw)`), or clears `net_out.diesel_units` if `cap_ratio <= 0`.
4. **Grid & Branch Contingencies:** Sets `grid_import_limit_kw = 0.0` and `grid_export_limit_kw = 0.0` when `grid_available=False`, and sets `line.in_service = False` for every ID in `scenario.outage_lines`.
5. **Custom User Scenarios:** Operators and tests can dynamically register custom scenarios via `POST /api/scenarios` into `gridguard.scenarios` (`persist_service.py`) without altering built-in definitions.
