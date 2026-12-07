# GridGuardAI Digital Twin — Independent Validation Report (`DT-6`)

Implemented in [schedule_validator.py](file:///d:/GridGuardAi/digital_twin/validation/schedule_validator.py) paired with the balanced AC Newton-Raphson solver in [power_flow.py](file:///d:/GridGuardAi/digital_twin/simulation/power_flow.py).

---

## 1. Independent Validation Protocol (Zero Self-Validation)

Optimization schedules from Pyomo/HiGHS or rule baselines are never marked feasible solely from solver termination status. Every trajectory undergoes 6 independent physical and numerical checks across all `24` hours:

1. **Power Balance Residual:** $\max_{t} \left| \text{Supply}(t) - \text{Demand}_{\text{served}}(t) - P_{\text{exp}}(t) - P_{\text{ch}}(t) \right| \le 10^{-3}\text{ kW}$.
2. **Battery SOC Conservation:** Verifies exact inter-hour evolution $E_s(t) = E_s(t-1) + (\eta^{\text{ch}} P_{\text{ch}} - P_{\text{dis}} / \eta^{\text{dis}})\Delta t$ across all 5 storage units (`max_soc_conservation_error_kwh <= 1e-3`).
3. **Simultaneous Asset Mutual Exclusion:** Verifies zero simultaneous BESS charge+discharge and zero simultaneous grid import+export hours (`== 0`).
4. **Diesel Generator Commitment Limits:** Verifies $P_d(t) \le P_d^{\max}$ and $P_d(t) \ge P_d^{\min}$ whenever unit is committed ($> 0.01\text{ kW}$).
5. **Network Topology Connectivity:** Runs `analyze_topology` to catch islanded buses during $N-1$ feeder outages or upstream substation trips.
6. **24-Hour Balanced AC Newton-Raphson Power Flow:** Solves nodal complex power mismatch equations for every hour $t \in [0, 23]$, returning bus $V_i \in [0.90, 1.10]\text{ pu}$, line current loading $\le 100\%$, substation transformer MVA loading $\le 100\%$, and true copper/iron AC losses (`kWh`).

---

## 2. Observed Physical Validation Findings (`dt_benchmark_results.json`)

| Validation Group | Outcome | Min V (pu) | Max Line (%) | Max Trafo (%) | Islanded Buses | Root Finding |
| --- | --- | :---: | :---: | :---: | --- | --- |
| **MILP across 6 baseline modes** (`baseline_normal`) | `VALIDATED_FEASIBLE` (6/6) | `0.93578–0.93790` | `45.67–45.87%` | `94.67–94.86%` | `[]` | Clean AC NR convergence in every hour (`4`–`5` iterations, mismatch $< 10^{-8}\text{ pu}$). |
| **MILP across 8 connected disturbance scenarios** | `VALIDATED_FEASIBLE` (8/8) | `0.92709–0.93790` | `45.67–65.18%` | `94.67–99.74%` | `[]` | Reactive headroom derating holds trafo MVA strictly $\le 99.74\%$. |
| **`no_optimization` across connected scenarios** | `VALIDATED_WITH_GRID_VIOLATIONS` (9/9) | `0.92114–0.93574` | `48.09–65.66%` | `101.49–119.08%` | `[]` (except outage) | Uncontrolled evening import/export violates `160 kVA` transformer thermal rating for `1`–`10` hours/day. |
| **`rule_based` across connected scenarios** | `VALIDATED_WITH_GRID_VIOLATIONS` (9/9) | `0.92299–0.94142` | `43.27–62.52%` | `101.49–117.36%` | `[]` (except outage) | Myopic BESS dispatch ignores substation $Q$ load, overloading transformer for `1`–`6` hours/day. |
| **`line_outage` (`LV1.101 Line 10` open)** | `VALIDATED_WITH_GRID_VIOLATIONS` (all 3 strategies) | `0.93574–0.94142` | `43.27–48.09%` | `76.22–92.85%` | `['LV1.101 Bus 1']` | Validator truthfully detects radial islanding on `LV1.101 Bus 1` (`24` h voltage violations on de-energized bus). |
| **`grid_blackout_islanded`** | `VALIDATED_WITH_GRID_VIOLATIONS` | `0.0` | `0.0%` | `0.0%` | All `15` buses | AC PF reports non-convergence/slack offline as physically expected when upstream grid is dead and zero grid-forming storage/diesel exist. |

---

## 3. Critical Engineering Catch During Independent Validation

During initial `DT-5` -> `DT-6` integration testing, constraining the MILP import/export bound only on active nameplate $P \le 160\text{ kW}$ allowed peak hours with reactive feeder demand (`~62–70 kVar`) + AC copper losses (`~2–3 kW`) to pass MILP cleanly while **failing independent AC validation at `108.0%` apparent power MVA loading** ($S = \sqrt{P^2 + Q^2} > 160\text{ kVA}$). Adding reactive-aware headroom $P_{\text{safe}}(t) = 0.94\sqrt{\max(S^2 - Q_{\text{est}}(t)^2, 0)}$ in `milp_optimizer.py` closed this gap without suppressing real stress signals or masking outages.
