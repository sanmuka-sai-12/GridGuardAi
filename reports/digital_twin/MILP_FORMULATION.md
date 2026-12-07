# GridGuardAI Classical MILP Formulation (`DT-5`)

Implemented in [milp_optimizer.py](file:///d:/GridGuardAi/digital_twin/optimization/milp_optimizer.py) using **Pyomo 6.11.0** and **HiGHS 1.16.1** (`pyomo.contrib.appsi.solvers.Highs`).

---

## 1. Sets & Parameters

- Time intervals: $t \in \mathcal{T} = \{0, \dots, T-1\}$, default $T=24$, step $\Delta t = 1.0\text{ h}$.
- Storage units: $s \in \mathcal{S}$ (`5` units in SimBench `LV1.101`, with ML-SOH-adjusted usable energy $E_s^{\text{eff}} = E_s^{\text{nom}} \cdot \text{SOH}$).
- Diesel generators: $d \in \mathcal{D}$ (`cat_c7_1_200kw`, rated $P_d^{\max} = 200\text{ kW}$, $P_d^{\min} = 40\text{ kW}$, ramp limit $R_d = 200\text{ kW/h}$, fuel slope $a_d$, intercept $b_d$ calibrated from `diesel.json`).
- Reactive-aware transformer active power limit:
  $$P_{\text{imp}}^{\text{safe}}(t) = 0.94 \sqrt{\max\left(S_{\text{trafo}}^2 - Q_{\text{est}}(t)^2,\; 0\right)}$$
  where $S_{\text{trafo}} = 160\text{ kVA}$ and $Q_{\text{est}}(t) = Q_{\text{nom}} \cdot \frac{D(t)}{D_{\text{nom}}}$ anticipates AC apparent power + copper/iron losses inside the copper-loss linearization so schedules clear the independent AC Newton-Raphson validator without overloading the transformer above `100%`.

---

## 2. Decision Variables

| Variable | Domain | Description |
| --- | --- | --- |
| $p_{\text{imp}}(t),\, p_{\text{exp}}(t) \ge 0$ | Continuous (`kW`) | Upstream substation import / export active power. |
| $y_{\text{imp}}(t) \in \{0, 1\}$ | Binary | Grid import mode (`1` = importing, `0` = exporting/idle). |
| $p_{\text{sol}}(t),\, p_{\text{sol}}^{\text{curt}}(t) \ge 0$ | Continuous (`kW`) | Utilized and curtailed solar PV generation. |
| $p_{\text{wnd}}(t),\, p_{\text{wnd}}^{\text{curt}}(t) \ge 0$ | Continuous (`kW`) | Utilized and curtailed wind generation. |
| $p_{\text{shed}}^{\text{nc}}(t),\, p_{\text{shed}}^{\text{crit}}(t) \ge 0$ | Continuous (`kW`) | Non-critical and critical load shedding. |
| $p_{\text{ch}}(s,t),\, p_{\text{dis}}(s,t) \ge 0$ | Continuous (`kW`) | BESS charge/discharge power. |
| $u_{\text{dis}}(s,t) \in \{0, 1\}$ | Binary | BESS discharge interlock (`1` = discharge, `0` = charge/idle). |
| $e_{\text{soc}}(s,t) \ge 0$ | Continuous (`kWh`) | Operational BESS state-of-energy (distinct from static ML `SOH%`). |
| $p_{\text{dies}}(d,t) \ge 0$ | Continuous (`kW`) | Diesel active power output. |
| $z_{\text{on}}(d,t),\, w_{\text{start}}(d,t) \in \{0, 1\}$ | Binary | Diesel online commitment and cold startup indicator. |

---

## 3. Physical & Operational Constraints

1. **Active Power Balance (`c_balance`):**
   $$p_{\text{imp}}(t) + p_{\text{sol}}(t) + p_{\text{wnd}}(t) + \sum_{s \in \mathcal{S}} p_{\text{dis}}(s,t) + \sum_{d \in \mathcal{D}} p_{\text{dies}}(d,t) = \left(D(t) - p_{\text{shed}}^{\text{nc}}(t) - p_{\text{shed}}^{\text{crit}}(t)\right) + p_{\text{exp}}(t) + \sum_{s \in \mathcal{S}} p_{\text{ch}}(s,t)$$
2. **Grid Mutual Exclusivity & Thermal Headroom (`c_grid_imp`, `c_grid_exp`):**
   $$p_{\text{imp}}(t) \le P_{\text{imp}}^{\text{safe}}(t)\, y_{\text{imp}}(t), \qquad p_{\text{exp}}(t) \le \min\left(0.88 P_{\text{exp}}^{\max},\, P_{\text{imp}}^{\text{safe}}(t)\right)\left(1 - y_{\text{imp}}(t)\right)$$
3. **Renewable Allocation (`c_sol`, `c_wnd`):**
   $$p_{\text{sol}}(t) + p_{\text{sol}}^{\text{curt}}(t) = P_{\text{sol}}^{\text{avail}}(t), \qquad p_{\text{wnd}}(t) + p_{\text{wnd}}^{\text{curt}}(t) = P_{\text{wnd}}^{\text{avail}}(t)$$
4. **Load Shedding Caps (`c_shed_nc`, `c_shed_crit`):**
   - Critical share $\alpha = 0.45$ by default: $p_{\text{shed}}^{\text{nc}}(t) \le (1-\alpha)D(t)$ and $p_{\text{shed}}^{\text{crit}}(t) \le \alpha D(t)$ (`0.0` forced in `critical_load_preservation` mode or `allow_load_shed=False`).
5. **BESS Dynamics & Interlocks (`c_ch_max`, `c_dis_max`, `c_soc_evol`, `c_soc_min`, `c_soc_max`):**
   $$p_{\text{ch}}(s,t) \le P_{s}^{\text{ch},\max}\left(1 - u_{\text{dis}}(s,t)\right), \qquad p_{\text{dis}}(s,t) \le P_{s}^{\text{dis},\max} u_{\text{dis}}(s,t)$$
   $$e_{\text{soc}}(s,t) = e_{\text{soc}}(s,t-1) + \left(\eta_s^{\text{ch}} p_{\text{ch}}(s,t) - \frac{1}{\eta_s^{\text{dis}}} p_{\text{dis}}(s,t)\right)\Delta t$$
   $$\left(\text{SOC}_s^{\min} + r_{\text{mode}}\right) E_s^{\text{eff}} \le e_{\text{soc}}(s,t) \le \text{SOC}_s^{\max} E_s^{\text{eff}}$$
6. **Diesel Commitment, Min-Load & Ramp Limits (`c_d_min`, `c_d_max`, `c_d_start`, `c_d_ramp_up`, `c_d_ramp_dn`):**
   $$P_d^{\min} z_{\text{on}}(d,t) \le p_{\text{dies}}(d,t) \le P_d^{\max} z_{\text{on}}(d,t), \qquad w_{\text{start}}(d,t) \ge z_{\text{on}}(d,t) - z_{\text{on}}(d,t-1)$$
   $$p_{\text{dies}}(d,t) - p_{\text{dies}}(d,t-1) \le R_d \Delta t + P_d^{\min} w_{\text{start}}(d,t)$$
   $$p_{\text{dies}}(d,t-1) - p_{\text{dies}}(d,t) \le R_d \Delta t + P_d^{\min} \left(1 - z_{\text{on}}(d,t)\right)$$

---

## 4. Objective Function & 6 Optimization Modes

Minimize total horizon economic + operational penalty objective:
$$\min \sum_{t \in \mathcal{T}} \Big[ \left(c_t^{\text{imp}} p_{\text{imp}}(t) - c_t^{\text{exp}} p_{\text{exp}}(t)\right)\Delta t + \sum_{d \in \mathcal{D}} \big( c_{\text{fuel}}(a_d p_{\text{dies}}(d,t) + b_d z_{\text{on}}(d,t))\Delta t + c_d^{\text{start}} w_{\text{start}}(d,t) \big) + \sum_{s \in \mathcal{S}} c_{\text{deg}} (p_{\text{ch}}(s,t) + p_{\text{dis}}(s,t))\Delta t + c_{\text{curt}} (p_{\text{sol}}^{\text{curt}}(t) + p_{\text{wnd}}^{\text{curt}}(t))\Delta t + \left(c_{\text{shed}}^{\text{nc}} p_{\text{shed}}^{\text{nc}}(t) + c_{\text{shed}}^{\text{crit}} p_{\text{shed}}^{\text{crit}}(t)\right)\Delta t \Big]$$

| Optimization Mode (`VALID_OPTIMIZATION_MODES`) | Parameter Weight Adjustments | Operational Intent |
| --- | --- | --- |
| `baseline_economic` | Baseline `optimization_assumptions.yaml` weights (`1.0x`) | Minimum net operating cost within thermal & asset bounds. |
| `renewable_priority` | Curtailment penalty $\times 8$ | Suppress PV/wind curtailment wherever storage/export capacity allows. |
| `battery_supported` | Degradation cost $\times 0.25$, diesel $\times 1.4$, reserve $+5\%$ SOC | Favor BESS cycling over diesel backup while keeping a 5% reserve buffer. |
| `diesel_supported` | Degradation cost $\times 4.0$, diesel cost $\times 0.85$ | Preserve BESS life during extended grid stress by biasing toward diesel. |
| `emergency_resilience` | Non-critical VOLL $\times 2$, critical VOLL $\times 10$, reserve $+10\%$ SOC | Protect critical feeders and retain 10% extra emergency reserve. |
| `critical_load_preservation` | `p_shed_crit[t] == 0.0`, critical VOLL $\times 25$ | Hard mathematical guarantee of 100% critical load service (returns `infeasible` if physically impossible). |

**Solver Configuration & Safety Handling:** Time limit `30.0 s`, relative MIP gap `0.005` (`0.5%`), `opt.config.load_solution = False` so Pyomo `appsi_highs` reports `TerminationCondition.infeasible` cleanly without unhandled runtime tracebacks, triggering explicit `OptimizationInfeasibleError` (`raise_on_infeasible=True`) or heuristic load-rationing fallback (`allow_fallback=True`).
