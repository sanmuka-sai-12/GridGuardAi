# Phase Q0 — Quantum Readiness Audit Report

**Project:** GridGuardAI (`v5.2-dt-1.0` -> Quantum Optimization Phase `Q0–Q13`)  
**Audited Branch:** `Digital_twin`  
**Audit Status:** **PASSED — Ready for Discrete QUBO / QAOA Integration**  

---

## 1. Release Gate & Baseline Subsystem Verification

| Subsystem | Verification Evidence | Gate Status | Modification Policy |
| --- | --- | --- | --- |
| **Data Pipeline (`v5.2`)** | Immutable Silver/Gold/SimBench datasets (`data/versions/v5.2/`) intact; pipeline unit tests passing. | **PASS** | **FROZEN — Do not modify** |
| **Classical ML (`M0–M11`)** | `python -m ml.scripts.validate_release` exited `0`; 11 models SHA-256 verified (`demand_nldc_hourly`, `solar_generation_hourly`, `wind_generation_hourly`, `battery_soh_rw`, etc.). | **PASS** | **FROZEN — Do not retrain** |
| **Digital Twin & MILP (`DT-0–DT-10`)** | `pytest digital_twin/tests/` -> `14 passed`; `pytest tests/ ml/tests/ digital_twin/tests/` -> `163 passed, 2 skipped`; 6/6 baseline modes & 8/8 connected contingencies `VALIDATED_FEASIBLE` under 24h AC Newton-Raphson PF. | **RELEASE_READY_WITH_LIMITATIONS** | **REUSE AS TRUSTED BASELINE** |
| **FastAPI & PostgreSQL** | `backend/main.py` serving `/api/digital-twin/*`, `/api/scenarios`, `/api/optimization/*`; Alembic `c2d3e4f5a6b7` on port `5433` live & verified. | **PASS** | **Extend additively for `/api/quantum/*`** |

---

## 2. Python Environment & Quantum Package Evaluation

Inspected `.venv` (`Python 3.11.7`, `numpy==2.4.6`, `scipy==1.17.1`, `pandas==3.1.1`, `pyomo==6.11.0`, `highspy==1.16.1`).

- **Dry-Run & Installation Verification:** Installed **`qiskit==2.6.3`** and **`qiskit-aer==0.18.4`** cleanly with zero downgrades to `numpy 2.4.6`, `scipy 1.17.1`, `pandas 3.1.1`, or `scikit-learn 1.9.1` (only `dill==0.4.1`, `rustworkx==0.18.1`, `stevedore==5.10.0` added alongside `qiskit` & `qiskit-aer`).
- **Decision:** Use **`Qiskit` + `Qiskit Aer`** as the sole primary quantum framework. Do not install overlapping frameworks (`PennyLane`, `Cirq`) to keep dependencies lean and deterministic.

---

## 3. Structural Decomposition of the Existing MILP (`milp_optimizer.py`)

In [milp_optimizer.py](file:///d:/GridGuardAi/digital_twin/optimization/milp_optimizer.py) (`T=24`, `|S|=5` storage units, `|D|=1` `CAT C7.1` diesel genset):

| Decision Class | Exact Symbols in `milp_optimizer.py` | Count (24h) | Suitable for QUBO / QAOA? | Engineering Decision |
| --- | --- | :---: | --- | --- |
| **Genuinely Binary Decisions** | `y_imp[t]` (24), `u_dis[s,t]` (120), `z_on[d,t]` (24), `w_start[d,t]` (24) | `192` | **Partially (too large raw: 192 qubits)** | Extract selected window-level discrete recovery commitments (`6`–`12` qubits). |
| **Continuous Power & Energy Flows** | `p_imp`, `p_exp`, `p_sol`, `p_sol_curt`, `p_wnd`, `p_wnd_curt`, `p_shed_nc`, `p_shed_crit`, `p_ch`, `p_dis`, `e_soc`, `p_dies` | `288+` | **No** | Discretizing continuous flows at precision explodes qubit requirements (`1,500–3,000+` qubits). Leave in continuous LP/MILP dispatch subproblem. |
| **Integer Parameters** | `horizon_hours=24`, `diesel_min_up_hours=1`, disturbance hour bounds | Parameters | **No** | Fixed scenario configuration inputs. |

---

## 4. Constraint Partition: QUBO Penalties vs. Classical AC Validation

1. **QUBO-Encodable Discrete Constraints (Penalty Terms):**
   - Maximum simultaneous action cardinality ($\sum x_i \le K_{\max}$) or slack-augmented cardinality limits.
   - Mutual exclusion pairs ($\lambda_{\text{mutex}} x_a x_b$ — e.g., never simultaneously shedding critical demand while keeping non-critical deferrable blocks energized, or committing unavailable failed assets).
   - Load-restoration precedence ($\lambda_{\text{prec}} x_{\text{noncrit}}(1 - x_{\text{crit}})$).
   - Minimum net emergency adequacy / outage coverage penalty across discrete capacity blocks.
2. **Must Remain Strictly Classical (`schedule_validator.py` & `power_flow.py`):**
   - Full AC nodal power flow ($P_i(V,\theta), Q_i(V,\theta)$).
   - Bus voltage limits (`0.90 .. 1.10 pu`).
   - Line current ampacity ($\le 100\%$) and `160 kVA` substation transformer MVA limits ($\sqrt{P^2+Q^2} \le S_{\text{cap}}$).
   - Exact radial topology connectivity and continuous battery SOC continuity (`e_soc[s,t]`).

---

## 5. Expected Qubit Counts & QAOA Experiment Scope

- **Core Discrete Recovery Problem (`discrete_recovery_v1`):** **`6` binary variables (`6` qubits, $2^6 = 64$ states)** — fast exact statevector + shot simulation, deterministic seeding, trivial debugging.
- **Multi-Period / Scaled Benchmark Series (`discrete_recovery_scaled`):** **`8`, `10`, and `12` binary variables (`8`–`12` qubits, $2^8 = 256$ to $2^{12} = 4096$ states)** — demonstrates QAOA scaling behavior cleanly without exceeding local CPU memory (`>16` qubits flagged as memory/runtime bottleneck in Q9).
- **Selected Target Scenarios (`DT-4` Reuse):** `baseline_normal`, `solar_collapse`, `wind_failure`, `demand_spike`, `battery_failure`, `line_outage`, `diesel_limitation`, `multi_disturbance`.
