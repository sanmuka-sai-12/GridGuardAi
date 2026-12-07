# Phase Q2 — Discrete QUBO Problem Selection Report

**Selected Primary Problem:** `discrete_recovery_v1` (**6 binary variables / 6 qubits**)  
**Scalability Benchmark Variant:** `discrete_recovery_scaled` (**8, 10, and 12 qubits**)  
**Deferred Candidate:** Full 24-hour continuous+switch grid MILP (`192+` binaries — unsuitable for NISQ QAOA).

---

## 1. Evaluated Candidate Formulations

| Candidate Problem | Operational Purpose | Binary Decision Variables | Var Count / Qubits | Encoding Approach | Classical Baseline | Suitability for QUBO / QAOA | Known Limitations |
| --- | --- | --- | :---: | --- | --- | --- | --- |
| **A. Contingency Discrete Recovery Dispatch (`discrete_recovery_v1`) — SELECTED** | Select emergency asset commitment (`CAT C7.1`, `BESS`), tiered load restoration (`Critical`, `Non-Critical T1`, `Non-Critical T2`), and solar export safety curtailments during any `DT-4` stress scenario. | `x_0`: Commit diesel (`CAT C7.1`)<br>`x_1`: Activate BESS peak discharge<br>`x_2`: Restore critical load (`45%`)<br>`x_3`: Restore priority non-critical (`30%`)<br>`x_4`: Restore deferrable non-critical (`25%`)<br>`x_5`: Engage surplus solar curtailment guard | `6` vars / `6` qubits | Direct binary indicator (`1` = activated/restored, `0` = off/shed) mapped via $x_i = (1 - z_i)/2$ | Exact `x` MILP/enumeration over identical window + full `DT-5` 24h HiGHS MILP | **HIGH:** Pure binary choice with sharp discrete precedence, asset unavailability exclusions, and quadratic thermal-balance penalties ($2^6 = 64$ states). | Window-level aggregate commitment requires classical LP/MILP + 24h AC Newton-Raphson solver to compute exact hourly bus voltages & continuous kW flows. |
| **B. Multi-Window Recovery Scaling (`discrete_recovery_scaled`) — BENCHMARK VARIANT** | Extend Candidate A across split morning/day/evening recovery windows for QAOA scalability testing. | Per-window discrete commit, storage, tiered restoration, and curtailment flags across `2`–`3` windows. | `8`, `10`, `12` vars / qubits | Direct multi-window binary vector | Exact QUBO enumerator + Simulated Annealing + Full HiGHS MILP | **MEDIUM-HIGH:** Benchmarks depth, shot noise, COBYLA convergence, and $2^n$ memory scaling up to `4,096` states (`12` qubits). | Beyond `14`–`16` qubits, local CPU statevector/shot sampling time and parameter plateauing grow rapidly. |
| **C. Full 24h Branch + Continuous Dispatch MILP — REJECTED** | Encode all `192` MILP binaries (`y_imp`, `u_dis`, `z_on`, `w_start`) + discretized continuous power/SOC flows across `24` hours. | Full 24h switch, storage, diesel, and binary-encoded power blocks. | `1,500–3,000+` qubits | Binary fixed-point encoding of continuous flows | Existing `DT-5` `milp_optimizer.py` (Pyomo + HiGHS) | **UNSUITABLE:** Prohibitive qubit count exceeds local simulation memory ($2^{1500}$ states) and NISQ hardware coherence. | Not meaningful for NISQ QAOA; HiGHS already solves `DT-5` globally in `< 0.5 s`. |

---

## 2. Detailed Specification of Selected Problem (`discrete_recovery_v1`)

For a given `DT-4` scenario (`ScenarioDefinition`), Digital Twin `NetworkModel` (`LV1.101`), and `ForecastWindow`, we extract stress-window aggregates over `[window_start, window_end)` (`T_w` hours, defaulting to disturbance window or peak evening hours if full-day):

- **Binary Vector $x \in \{0, 1\}^6$:**
  - $x_0$ (`commit_diesel_backup`): Activate diesel generation (`CAT C7.1`, available capacity $P_{\text{dies}}^{\text{avail}}$ from scenario `diesel_cap_ratio * rated_kw`).
  - $x_1$ (`activate_bess_discharge`): Activate BESS discharging (`min(max_discharge_kw, usable_energy / T_w)` conditioned on `battery_available`).
  - $x_2$ (`restore_critical_feeder`): Serve critical load share ($\alpha = 0.45 \cdot \bar{D}_w$).
  - $x_3$ (`restore_noncrit_commercial`): Serve tier-1 non-critical commercial load ($0.30 \cdot \bar{D}_w$).
  - $x_4$ (`restore_noncrit_deferrable`): Serve tier-2 deferrable non-critical load ($0.25 \cdot \bar{D}_w$).
  - $x_5$ (`curtail_surplus_pv`): Activate controlled PV export curtailment clipping ($P_{\text{curt}}$ reduction during peak generation).
- **Exact Digital Twin Grounding:** Every energy cost coefficient ($c_{\text{fuel}}, c_{\text{deg}}, c_{\text{imp}}, c_{\text{curt}}, \text{VOLL}_{\text{crit}}, \text{VOLL}_{\text{nc}}$) and power limit ($160\text{ kVA}$ transformer thermal limit, SOH-adjusted `390.741 kWh` BESS capacity, `CAT C7.1` $200\text{ kW}$ diesel fuel linearization) comes verbatim from `digital_twin/config/optimization_assumptions.yaml` and `SimBench LV1.101`.
