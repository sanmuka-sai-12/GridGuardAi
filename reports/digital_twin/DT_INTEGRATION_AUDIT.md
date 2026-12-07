# GridGuardAI — Digital Twin & Classical Optimization Integration Audit (`Phase DT-0`)

- **Branch:** `Digital_twin` (`49cb7df` synced from `ml`)
- **Dataset Baseline:** `v5.2` (`data/versions/v5.2/` — immutable read-only)
- **ML Subsystem:** `ml/` (`v5.2-ml-1.0`, `11` registered tasks in `artifacts/ml/metadata/model_registry.json`)
- **Database:** PostgreSQL (`alembic head c2d3e4f5a6b7`, `is_postgres_available() == True`)

---

## 1. Existing Reusable Components Verified

### 1.1 ML Inference Subsystem (`ml/`)
- **Entry Point:** `ml.inference.EnergyPredictor(task_id).load_model()` with SHA-256 checksum validation (`ml/inference/model_loader.py`) against `artifacts/ml/metadata/model_registry.json`.
- **Available Active Regression Tasks (`10` forecasting/SOH + `1` anomaly):**
  - National Hourly Demand: `demand_grid_sentinel_hourly` (`MW`, Test `R² = 0.9926`, `RMSE = 1,803.58 MW`, ends `2024-04-30`) & `demand_nldc_hourly` (`MW`, Test `R² = 0.9844`, `RMSE = 2,757.76 MW`, ends `2025-06-24`).
  - Feeder Load: `feeder_godishala_hourly` (`kW`, Test `R² = 0.9144`, `RMSE = 324.43 kW`, `1`-year `2021`) & `feeder_ceew_bareilly` (`kWh`, Test `R² = 0.7191`, `RMSE = 2.116 kWh`).
  - Solar Generation: `solar_generation_hourly` (`MW`, Test `R² = 0.9945`, `RMSE = 1,671.47 MW`, NOAA night=`0.0 MW`, daylight-conditioned `conformal_point` `P10`/`P50`/`P90`, `74.72%` overall / `56.64%` daylight empirical test coverage vs nominal `80%`).
  - Wind Generation: `wind_generation_hourly` (`MW`, Test `R² = 0.9878`, `RMSE = 608.21 MW`, `77.81%` test coverage).
  - Battery SOH: `battery_soh_rw` (`%`, `random_forest` on strict 21-feature allowlist, `RW9 -> RW11` `RMSE = 7.28%`, `R² = 0.7433`).
  - Microgrid Anomaly: `anomaly_battery_microgrid` (`is_confirmed_fault == False` always enforced).
  - Blocked: `diesel_and_simbench_research_only` (`RESEARCH_ONLY`, blocked with `InvalidInputError`).

### 1.2 SimBench & Simulation-Ready Datasets (`data/versions/v5.2/simulation_ready/`)
- **SimBench Network (`simulation_ready/simbench/`):** Complete topology Parquets across `1,159` German subnets (`105,814` buses, `34,772` lines, `686` transformers, `73,589` switches, `45,041` loads, `8,497` RES units, `2,469` storage units, `35,136` 15-min profile timesteps):
  - **Recommended Default Benchmark Feeder — `LV1.101`:** `42` SimBench nodes (contracting via `28` closed switches into **`15` electrical buses**: `1` HV slack bus `MV1.101 Bus 4` @ `20 kV` + `14` LV feeder buses `LV1.101 Bus 1..14` @ `0.4 kV`), connected through **`1` substation transformer (`MV1.101-LV1.101-Trafo 1`, `0.16 MVA 20/0.4 kV`, `vmImp=4.0%`, `pCu=2.35 kW`)** and **`13` radial cables (`NAYY 4x150SE 0.6/1kV`, `r=0.2067 Ohm/km`, `x=0.080425 Ohm/km`, `iMax=270 A`)**, serving **`28` loads (`181.3 kW` nominal)**, **`8` PV RES (`468.2 kW` nominal)**, and **`5` PV BESS units (`412.0 kWh`, `206.0 kW`, `eta=0.95`)**.
- **Validated Equipment & Optimization References (`simulation_ready/` & `energy.equipment_references`):**
  - Diesel Generator Catalog (`diesel.json` / `CAT_C7.1`): `cat_c7_1_200kw` (`200 kW` rated, `40 kW` min load, real Caterpillar fuel points `13.8 / 31.6 / 44.3 / 56.4 L/hr` at `25/50/75/100%` load, `fuel_cost_per_liter = 1.15`, `startup_cost_currency = 25.0`) and `cat_3512b_1400kw` (`1,400 kW` rated, `280 kW` min load).
  - Reference Wind (`iea_reference_3.4mw_130`): `3.4 MW` utility / optional `85 kW` microgrid scaled mode (`cut_in = 3.0 m/s`, `cut_out = 25.0 m/s`).
  - India BESS Reference (`battery.json` / `battery_fleet_params.json`): `30.72 kWh` unit (`15 kW` charge/discharge, `eta_c = eta_d = 0.95`, `roundtrip = 0.9025`, `soc_min = 15%`, `soc_max = 95%`, `soc_initial = 41.88%`).
  - Operating Limits (`network_limits.json`): `voltage_min_pu = 0.90`, `voltage_max_pu = 1.10`, `max_line_loading_pct = 100.0`.
  - Pre-seeded DB & JSON Scenarios (`7` rows in `gridguard.scenarios`): `baseline_normal`, `solar_collapse`, `wind_failure`, `demand_spike`, `line_outage`, `battery_failure`, `diesel_limitation`.

### 1.3 Backend & PostgreSQL (`backend/main.py`, `data_platform/db/`)
- FastAPI `0.165.0` scaffold with CORS (`localhost:5173`) and `/api/health`.
- SQLAlchemy `2.1.9` + `psycopg 3.3.9` session engine (`data_platform.db.session.get_session_factory()`, `is_postgres_available()`).
- Existing PostgreSQL `gridguard` schema tables (`gridguard.scenarios`, `gridguard.optimization_results`, `gridguard.simulation_records`).

---

## 2. Dependency Audit & Missing Components

| Component | Audit Status in `.venv` | Resolution |
|---|---|---|
| **Pyomo + HiGHS MILP** | Originally missing; **`pyomo 6.11.0`** + **`highspy 1.16.1`** installed cleanly with zero package downgrades (`appsi_highs.available() == True`). | Direct Pyomo `ConcreteModel` + `appsi_highs` solver! |
| **HTTP Client (`httpx`)** | Originally missing; **`httpx 0.29.0`** installed cleanly for FastAPI `TestClient`. | Integrated for DT-9 API tests. |
| **Pandapower (`pandapower 3.5.6`)** | Dry-run `pip install` revealed strict pin **`pandas~=2.3`**, which would downgrade frozen `pandas 3.1.1` used by `data_platform` and `ml` `.joblib` models (**blocked by Rule 3 & Rule 5**). | **Transparent Physics Resolution:** Implemented an exact sparse $Y_{\text{bus}}$ **AC Newton-Raphson Power Flow + DC Linearized OPF solver** via `scipy.sparse.linalg.spsolve` (`scipy 1.17.1`, `numpy 2.4.6`, `networkx 3.6.1`) directly consuming SimBench $\pi$-line (`r, x, b, iMax`), transformer (`sR, vmHV, vmLV, vmImp, pCu`), closed-switch bus merging (`Switch.cond`), and PQ/Slack constraints. Cross-checked against Ohm's Law / KCL / KVL. |

### Missing Functional Layers to Build (`DT-1 .. DT-10`)
1. `digital_twin/` package (`core`, `network`, `topology`, `assets`, `simulation`, `scenarios`, `optimization`, `validation`, `services`, `tests`).
2. Normalized ML-to-asset adapter distinguishing German SimBench static buses from Indian regional ML forecast shapes (`EnergyPredictor`), and separating battery SOH (% capacity health factor) from real-time SOC (% state of charge).
3. Multi-period Pyomo/HiGHS MILP engine supporting all `6` dispatch modes, explicit cost/assumption registry, binary charge/discharge exclusivity, generator commitment/min-up/ramp constraints, infeasible diagnostics, and heuristic fallback reporting.
4. Independent sparse AC Newton-Raphson + DC power-flow validator verifying thermal branch loading, transformer MVA loading, and bus voltage magnitude bands (`0.90–1.10 pu`) on top of MILP dispatch schedules.
5. Backend FastAPI routers under `/api/digital-twin/*`, `/api/scenarios/*`, `/api/optimization/*` wired to PostgreSQL (`gridguard.*`).

---

## 3. Risks, Limitations & Design Rules

1. **Geography & Scale Separation:** SimBench is a German 50 Hz benchmark topology, while active ML models forecast India national/feeder MW/kW telemetry. Forecasting integration maps normalized ML diurnal shapes (`y_pred / scale_ref`) onto SimBench feeder loads/PV (`LV1.101`: `181.3 kW` load, `468.2 kW` PV) or configured Indian microgrid demonstrations without misrepresenting SimBench as a live Indian grid.
2. **SOH vs SOC Separation:** `battery_soh_rw` (`~40–100%` capacity fade estimate from NASA 18650 pulses) scales *effective usable energy ceiling* (`E_eff_kwh = E_nom_kwh * (soh_pct / 100.0)`), NEVER replacing operational time-varying energy balance $E(t)$ / `SOC(t)`.
3. **Uncertain Interval Calibration Caveat:** As documented in [ML_COMPLETE_REPORT.md](file:///d:/GridGuardAi/docs/ML_COMPLETE_REPORT.md), empirical test `[P10, P90]` coverage ranges `70.8%–79.4%` (`56.6%` solar daylight-only), so P10/P90 bounds are surfaced as advisory stress bounds rather than exact 80% statistical guarantees.
4. **No Cost Fabrication:** Cost coefficients not explicitly present in `diesel.json` (`fuel_cost_per_liter=1.15`, `startup_cost=25.0`)—such as grid TOU tariff (`tariff_inr_or_eur_per_kwh`), BESS degradation throughput cost, curtailment penalty, and VOLL (value of lost load shedding)—are stored in an explicit, versioned, source-tagged assumptions config (`digital_twin/config/optimization_assumptions.yaml`) and flagged clearly as configurable assumptions.
5. **Dual Scenario Line Compatibility:** Pre-seeded DB `line_outage` specifies `dcline 5` (EHV HVDC line not inside radial LV feeder `LV1.101`). Topology engine handles both exact matched outages (e.g. `LV1.101 Line 10`) cleanly AND warns/marks unmapped EHV IDs or targets an explicit `LV1.101` feeder contingency cleanly so islanding vs rerouting physics is rigorously exercised.

---

## 4. Proposed Architecture

```
ml/inference/EnergyPredictor (v5.2-ml-1.0, SHA-256 verified)
          │
          ▼
digital_twin/services/forecast_adapter.py  (Units, Timestamps, Normalized Shape + SOH->E_max, P10/P50/P90)
          │
          ▼
digital_twin/network/ + topology/ + assets/ (SimBench LV1.101 15-bus + Caterpillar Diesel + India/SimBench BESS)
          │
          ▼
digital_twin/scenarios/                     (8+ Reproducible Scenarios; zero source mutation)
          │
          ▼
digital_twin/optimization/                  (Pyomo + HiGHS MILP, 6 Modes, Heuristic Fallback)
          │
          ▼
digital_twin/simulation/ + validation/      (Sparse Y-bus AC Newton-Raphson PF + Feasibility Gate)
          │
          ▼
backend/ (FastAPI /api/digital-twin, /api/scenarios, /api/optimization) + PostgreSQL (gridguard.*)
```
