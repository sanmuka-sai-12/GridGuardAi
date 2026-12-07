# GridGuardAI Digital Twin Architecture (`DT-1` – `DT-8`)

**Project Version:** `v5.2-dt-1.0`  
**Active Branch Scope:** `Digital_twin`  
**Dataset Version Preserved:** `v5.2` (immutable)  
**ML Subsystem Preserved:** `v5.2-ml-1.0` (`M0–M11`, 11 SHA-256 verified models)  

---

## 1. Architectural Overview & System Boundaries

The GridGuardAI Digital Twin subsystem (`digital_twin/`) forms the middle decision-support simulation and deterministic optimization layer between completed ML forecasting (`ml/`) and future recovery layers. It models a three-phase balanced distribution grid (`SimBench LV1.101`), ingests ML operational forecasts + battery health predictions safely, injects reproducible fault/stress scenarios, solves multi-period Classical Mixed-Integer Linear Programming (`Pyomo` + `HiGHS`), and validates every resulting dispatch trajectory against an independent AC Newton-Raphson power-flow engine before optional persistence in PostgreSQL (`gridguard.*`).

> [!IMPORTANT]
> **Simulation & Decision-Support Boundary:** This subsystem does NOT connect to SCADA/EMS hardware and provides zero live physical actuation endpoints. Every optimization run uses SimBench German benchmark topology (`50 Hz`, `20 kV / 0.4 kV`) paired with normalized shape-scaled Indian regional ML forecasts and explicitly tagged economic assumptions.

```mermaid
flowchart LR
    ML["ML Inference (ml/ EnergyPredictor)"] --> FA["DT-2 ForecastAdapter\n(shape scaling & SOH factor)"]
    SB["v5.2 SimBench Parquets + CAT C7.1"] --> NL["DT-1/DT-3 SimBenchLoader\n(union-find switches + assets)"]
    FA --> SE["DT-4 ScenarioEngine\n(10 deterministic contingencies)"]
    NL --> SE
    SE --> TOPO["TopologyGraph\n(radiality & islands)"]
    SE --> MILP["DT-5 Pyomo + appsi_highs MILP\n(6 optimization modes + Q derating)"]
    TOPO --> MILP
    MILP --> VAL["DT-6 ScheduleValidator\n(algebra + 24h SciPy AC NR PF)"]
    VAL --> API["DT-8 FastAPI Router + Postgres\n(gridguard.scenarios / results)"]
```

---

## 2. Package Layout (`digital_twin/` & `backend/`)

| Layer | Module(s) | Primary Responsibility |
| --- | --- | --- |
| **Config & Domain** | [dt_config.yaml](file:///d:/GridGuardAi/digital_twin/config/dt_config.yaml), [optimization_assumptions.yaml](file:///d:/GridGuardAi/digital_twin/config/optimization_assumptions.yaml), [models.py](file:///d:/GridGuardAi/digital_twin/core/models.py), [config_loader.py](file:///d:/GridGuardAi/digital_twin/core/config_loader.py), [exceptions.py](file:///d:/GridGuardAi/digital_twin/core/exceptions.py) | Typed dataclasses (`NetworkModel`, `ForecastWindow`, `ScenarioDefinition`, `StorageAsset`, `DieselAsset`), YAML config loading, domain exceptions. |
| **Network Loader** | [simbench_loader.py](file:///d:/GridGuardAi/digital_twin/network/simbench_loader.py) | Parses SimBench Parquets (`Node`, `Line`, `LineType`, `Transformer`, `TransformerType`, `Switch`, `Load`, `RES`, `Storage`) with union-find switch merging (`28` closed switches merging `42` nodes into `15` electrical buses). |
| **Topology Analyzer** | [topology_graph.py](file:///d:/GridGuardAi/digital_twin/topology/topology_graph.py) | Builds NetworkX multigraph, detects main energized slack component (`MV1.101 Bus 4`), isolated/islanded buses, radial vs. meshed loops, and unserved islanded nominal load. |
| **Asset Factory** | [asset_builder.py](file:///d:/GridGuardAi/digital_twin/assets/asset_builder.py) | Fits `CAT C7.1` (`200 kW`) piecewise/linear fuel curve (`slope`, `intercept`) from `diesel.json`; isolates `indian_microgrid_95kw_demo` (`95 kW/85 kW/240 kWh/100 kW`) away from native SimBench defaults. |
| **ML Adapter** | [forecast_adapter.py](file:///d:/GridGuardAi/digital_twin/services/forecast_adapter.py) | Loads SHA-256 verified models (`demand_nldc_hourly`, `solar_generation_hourly`, `wind_generation_hourly`, `battery_soh_rw`), aligns exact timestamps, scales train/val peaks, separates `soh_percent` vs `SOC(t)`, carries M7 empirical coverage caveats. |
| **AC Power Flow** | [power_flow.py](file:///d:/GridGuardAi/digital_twin/simulation/power_flow.py) | Balanced AC Newton-Raphson solver (`scipy.sparse.linalg.spsolve`) computing bus $V_i$ (pu), $\theta_i$ (rad), branch $\text{loading \%}$, transformer MVA loading %, and AC losses (`kW`), cleanly avoiding `pandapower`'s `pandas~=2.3` pin conflict on frozen `pandas 3.1.1`. |
| **Scenario Engine** | [scenario_engine.py](file:///d:/GridGuardAi/digital_twin/scenarios/scenario_engine.py) | 10 reproducible cloned scenarios across demand, solar, wind, battery, diesel, line outage, multi-disturbance, and blackout infeasibility probes. |
| **MILP & Baselines** | [milp_optimizer.py](file:///d:/GridGuardAi/digital_twin/optimization/milp_optimizer.py), [baselines.py](file:///d:/GridGuardAi/digital_twin/optimization/baselines.py), [benchmark_runner.py](file:///d:/GridGuardAi/digital_twin/optimization/benchmark_runner.py) | 6-mode Pyomo MILP using direct `pyomo.contrib.appsi.solvers.Highs`, reactive transformer derating $0.94\sqrt{S^2 - Q^2}$, plus `no_optimization` and `rule_based` comparators. |
| **Validation** | [schedule_validator.py](file:///d:/GridGuardAi/digital_twin/validation/schedule_validator.py) | Independent post-solve check: energy balance residual, SOC continuity, simultaneous charge/discharge or import/export guards, and 24-hour AC NR power flow. |
| **Service, DB & API** | [dt_service.py](file:///d:/GridGuardAi/digital_twin/services/dt_service.py), [persistence_service.py](file:///d:/GridGuardAi/digital_twin/services/persistence_service.py), [digital_twin.py](file:///d:/GridGuardAi/backend/routers/digital_twin.py), [main.py](file:///d:/GridGuardAi/backend/main.py) | FastAPI endpoints + PostgreSQL upsert/insert into `gridguard.scenarios`, `gridguard.optimization_results`, `gridguard.simulation_records`. |

---

## 3. SimBench Topology & Hybrid Equipment Summary (`LV1.101`)

| Network Attribute | Verified `LV1.101` Value (`simbench_lv1_hybrid_india_wind`) | Source |
| --- | --- | --- |
| **Slack / Upstream Bus** | `MV1.101 Bus 4` (`20.0 kV`) | `SimBench Node.parquet` |
| **Electrical Buses** | `15` (consolidated from `42` raw nodes across `28` closed `Switch.cond=False` / closed breakers) | `SimBench Switch.parquet` |
| **Distribution Lines** | `13` (`NAYY 4x150SE 0.6/1kV`, `0.208 Ohm/km`, `0.08 Ohm/km`, `i_max=0.27 kA`) | `SimBench Line.parquet` & `LineType` |
| **Substation Transformer** | `1` (`MV1.101-LV1.101-Trafo 1`, `20.0 kV -> 0.4 kV`, `0.16 MVA` / `160 kVA` limit) | `SimBench Transformer.parquet` |
| **Loads** | `28` buses/feeders totaling `181.3 kW` nominal (`q_nominal_kvar` preserved from `SimBench`) | `SimBench Load.parquet` |
| **Renewables (RES)** | `9` units (`8` SimBench PV units = `468.2 kW` + `1` IEA scaled wind unit = `85.0 kW`) | `SimBench RES.parquet` + `assumptions` |
| **Storage (BESS)** | `5` units (`412.0 kWh` nominal, `390.741 kWh` SOH-derated at `94.84%` ML SOH, `206.0 kW` charge/discharge) | `SimBench Storage.parquet` + `battery.json` eff `0.95` |
| **Backup Diesel** | `1` (`cat_c7_1_200kw`, `200.0 kW` rated, `40.0 kW` min load, `1.15/L`, `$25.0` startup) | `v5.2/optimization_input/diesel.json` |

---

## 4. Separation of Concerns: Physics Data vs. Assumptions vs. ML SOH

1. **SimBench German Origin vs. Indian ML Forecasts:** All network admittances, nominal bus voltage bases (`20 kV`, `0.4 kV`), and `160 kVA` thermal caps originate from SimBench German `LV1.101`. Only the *normalized* `24 h` demand, solar, and wind time-series shapes (`P_ml(t) / ref_peak`) come from verified Indian ML models (`demand_nldc_hourly`, `solar_generation_hourly`, `wind_generation_hourly`).
2. **ML `soh_percent` vs. Operational `SOC(t)`:** The battery ML model (`battery_soh_rw`, predicted `soh_percent = 94.84%`) is applied once to reduce usable BESS energy capacity (`effective_energy_kwh = 412.0 * 0.9484 = 390.741 kWh`). It is **never** passed into SOC state initialization or used interchangeably with dynamic operational `SOC(t)` (`e_soc[s, t]`).
3. **Configurable Operational Assumptions:** Utility TOU tariffs (`0.08` off-peak / `0.15` peak / `0.04` export credit), BESS cycle degradation (`0.03 / kWh`), curtailment penalty (`0.06 / kWh`), and VOLL tiers (`1.50` non-critical / `12.00` critical `currency/kWh`) live strictly in [optimization_assumptions.yaml](file:///d:/GridGuardAi/digital_twin/config/optimization_assumptions.yaml) tagged `configurable_assumption`.
