# Phase Q3 — QUBO Mathematical Formulation Report

Implemented in [qubo_builder.py](file:///d:/GridGuardAi/quantum/qubo/qubo_builder.py) (`build_recovery_qubo`, `evaluate_qubo_components`, `run_penalty_sensitivity`) and [classical_solver.py](file:///d:/GridGuardAi/quantum/qubo/classical_solver.py).

---

## 1. Mathematical Formulation (`Symmetric Quadratic Form`)

All discrete contingency recovery models are formulated in exact symmetric QUBO form:
$$Q_{\text{total}}(x) = x^T Q_{\text{total}} x + C_{\text{obj}} + C_{\text{pen}}, \qquad x \in \{0, 1\}^n$$
where $Q_{\text{total}} = Q_{\text{obj}} + Q_{\text{pen}}$ is strictly symmetric ($Q_{ij} = Q_{ji} = \tfrac{1}{2} W_{ij}$ for $i \neq j$), cleanly separating pure operational economics ($Q_{\text{obj}}$) from hard/soft constraint penalties ($Q_{\text{pen}}$).

---

## 2. Decision Variables (`discrete_recovery_v1`, $n = 6$ Qubits)

| Index | Symbol | Variable Name | Operational Role | Capacity / Basis |
| :---: | :---: | --- | --- | --- |
| `0` | $x_0$ | `commit_diesel_backup` | Commit `CAT C7.1` diesel generator during contingency window $W$ | $200.0\text{ kW} \times \text{diesel\_cap\_ratio}$ (`diesel.json`) |
| `1` | $x_1$ | `activate_bess_discharge` | Enable BESS peak shaving/discharge across window $W$ | $206.0\text{ kW} / 390.741\text{ kWh}$ SOH-adjusted |
| `2` | $x_2$ | `restore_critical_feeder` | Serve critical load block ($\alpha = 45\%$ of demand) | `critical_share = 0.45` |
| `3` | $x_3$ | `restore_noncrit_commercial` | Serve tier-1 commercial non-critical block ($30\%$) | `noncrit_t1_share = 0.30` |
| `4` | $x_4$ | `restore_noncrit_deferrable` | Serve tier-2 deferrable non-critical block ($25\%$) | `noncrit_t2_share = 0.25` |
| `5` | $x_5$ | `curtail_surplus_pv` | Engage peak PV export protection curtailment ($25\%$ peak clipping) | PV surplus / export threshold |

---

## 3. Operational Objective Matrix ($Q_{\text{obj}}$)

Baseline unserved constant $C_{\text{obj}} = \text{VOLL}_{\text{crit}} E_{\text{crit}} + \text{VOLL}_{\text{nc1}} E_{\text{nc1}} + \text{VOLL}_{\text{nc2}} E_{\text{nc2}}$ (using configurable VOLL tiers `12.00`, `1.50`, `1.25 currency/kWh` from `optimization_assumptions.yaml`):
1. **Load Restoration Net Gain:** $c_k = -(\text{VOLL}_k - \bar{c}_{\text{imp}})\, E_k$ for $k \in \{2, 3, 4\}$.
2. **Diesel Activation Cost:** $c_0 = c_{\text{fuel}}(a_d E_{\text{dies}} + b_d T_w) + c_{\text{start}} - 0.50\,\bar{c}_{\text{imp}}\min(E_{\text{dies}}, E_{\text{unbacked}} + 0.25 D_w)$.
3. **BESS Cycle & TOU Arbitrage:** $c_1 = c_{\text{deg}} E_{\text{bess}} - \max((\bar{c}_{\text{imp}} - 0.08)E_{\text{bess}},\, 0.04 E_{\text{bess}})$.
4. **Surplus PV Protection:** $c_5 = (c_{\text{curt}} + \bar{c}_{\text{exp}}) E_{\text{curt}} - 0.25\min(E_{\text{curt}}, E_{\text{surplus\_excess}})$.

---

## 4. Constraint Penalty Terms & Coefficient Scaling ($Q_{\text{pen}}$)

Let $\Delta E_{\text{ref}} = \max(\sum_i |Q_{\text{obj}, ii}|,\, 100.0)$ be the scenario operational cost scale (`15,807.15` on `demand_spike`). Penalty coefficients scale automatically via `quantum_config.yaml`:
- **Asset Unavailability ($\lambda_{\text{unavail}} = 1.50\,\Delta E_{\text{ref}}$):** $\sum_{i \notin \text{avail}} \lambda_{\text{unavail}} x_i$ (locks out failed BESS / offline diesel).
- **Load Restoration Precedence ($\lambda_{\text{prec}} = 0.90\,\Delta E_{\text{ref}}$):**
  $$\lambda_{\text{prec}}\!\left[ x_3(1 - x_2) + x_4(1 - x_2) + 0.5\, x_4(1 - x_3) \right]$$
  strictly enforces $\text{Critical} \to \text{Commercial T1} \to \text{Deferrable T2}$.
- **Depleted-PV Curtailment Mutex ($\lambda_{\text{mutex}} = 0.60\,\Delta E_{\text{ref}}$):** Penalizes unnecessary PV clipping ($0.35\lambda_{\text{mutex}} x_5$) when solar availability is collapsed (`solar_multiplier < 0.5`).
- **Hourly Thermal Adequacy Balance ($\lambda_{\text{therm}} = 0.35\,\Delta E_{\text{ref}}$):** Applied whenever hourly net demand exceeds safe `160 kVA` substation transformer active headroom ($\text{safe\_supply\_ratio} < 0.96$):
  $$\lambda_{\text{therm}} \left( w^T x - c_{\text{safe}} \right)^2$$
  where $c_{\text{safe}} = 1 - E_{\text{unbacked}} / D_w$ is integrated per hour (so midday PV surplus never masks evening/night deficits!).

---

## 5. Penalty Sensitivity Verification (`demand_spike`, Verified)

From [quantum_benchmark_results.json](file:///d:/GridGuardAi/reports/quantum/quantum_benchmark_results.json) (`ref_span = 15807.1502`):

| Multiplier | Optimal Bitstring | $Q_{\text{total}}$ | $Q_{\text{obj}}$ | $Q_{\text{pen}}$ | QUBO Valid |
| :---: | :---: | :---: | :---: | :---: | :---: |
| `0.25x` | `011110` | `290.693562` | `288.705945` | `1.987617` | `True` |
| `0.50x` | `011110` | `292.681179` | `288.705945` | `3.975234` | `True` |
| `1.00x` | `011110` | `296.656413` | `288.705945` | `7.950467` | `True` |
| `2.00x` | `011110` | `304.606880` | `288.705945` | `15.900935` | `True` |
| `5.00x` | `011110` | `328.458281` | `288.705945` | `39.752336` | `True` |

**Limitation Identified & Honored:** Soft quadratic balance penalties inside QUBO alone do not prove bus voltage or transformer apparent power $S=\sqrt{P^2+Q^2} \le 160\text{ kVA}$ limits (`011110` still overloads AC PF on `demand_spike`). Every QAOA candidate therefore undergoes mandatory Phase Q7 classical AC Newton-Raphson verification.
