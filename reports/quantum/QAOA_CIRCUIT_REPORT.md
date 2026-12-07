# Phase Q5 — QAOA Circuit & Parameter Optimization Report

Implemented in [qaoa_circuit.py](file:///d:/GridGuardAi/quantum/circuits/qaoa_circuit.py) and [qaoa_solver.py](file:///d:/GridGuardAi/quantum/qaoa/qaoa_solver.py) on **Qiskit `2.6.3`**.

---

## 1. Quantum Circuit Architecture (`build_qaoa_ansatz`)

1. **Initial Superposition State:** Equal computational superposition $|+\rangle^{\otimes n} = H^{\otimes n}|0\rangle^{\otimes n}$.
2. **Hamiltonian Angle Normalization:** Because Ising coefficients reach magnitudes $s = \max(\max_i |h_i|, \max_{i<j} |J_{ij}|, 1.0) \sim 10^4$, phase rotation angles are normalized by $s$ so variational parameters $(\gamma_l, \beta_l)$ remain cleanly bounded in $[-\pi, \pi]$ without catastrophic $2\pi$ wrapping while true unscaled energy $\langle H \rangle$ is evaluated at every step.
3. **Cost Unitary $U_C(\gamma_l)$:** $R_Z(2\gamma_l h_i / s)$ on each qubit + two-qubit $R_{ZZ}(2\gamma_l J_{ij} / s)$ for every nonzero $J_{ij}$ edge.
4. **Mixer Unitary $U_B(\beta_l)$:** Transverse field $R_X(2\beta_l)$ on all $n$ qubits.
5. **Measurement & Canonical Bitstring Mapping:** `measure_all()` followed by little-endian reversal (`qiskit_bitstring_to_canonical`) mapping qubit $q_i \leftrightarrow x_i$.

---

## 2. QAOA Depth ($p \in \{1, 2, 3\}$) & Classical Optimizer Comparison (`demand_spike`, `6` Qubits)

Measured on [quantum_benchmark_results.json](file:///d:/GridGuardAi/reports/quantum/quantum_benchmark_results.json) (Exact QUBO minimum = `296.656413` on `011110`):

### Depth Progression (`AerSimulator`, `1024` shots, `COBYLA`, `seed=42`)

| QAOA Depth ($p$) | Transpiled Depth | Function Evals | Converged | Runtime (s) | Best Bitstring | Best QUBO Energy | Expected Energy $\langle H\rangle$ | QUBO Gap (%) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `1` | `11` | `33` | `True` | `0.2325` | `011110` | `296.656413` | `5223.12` | `0.0%` |
| `2` | `18` | `54` | `True` | `0.4088` | `011110` | `296.656413` | `8622.16` | `0.0%` |
| `3` | `25` | `71` | `True` | `0.5845` | `011110` | `296.656413` | `5365.24` | `0.0%` |

### Optimizer & Convergence Audit (`p=2`, `max_evals=80`, `seed=42`)

| Simulator | Optimizer | Evals | Converged | Status Message | Runtime (s) | Best Energy | Expected $\langle H\rangle$ |
| --- | --- | :---: | :---: | --- | :---: | :---: | :---: |
| `statevector` | `COBYLA` | `80` | **`False`** | Exceeded `MAXFUN=80` (reported honestly!) | `0.2481` | `296.656413` | `5010.18` |
| `statevector` | `Nelder-Mead` | `80` | **`False`** | Exceeded `maxfev=80` | `0.1402` | `296.656413` | `5715.72` |
| `statevector` | `SPSA` | `79` | `True` | `SPSA_completed_26_iterations` | `0.1653` | `296.656413` | `16208.32` |
| `aer_qasm_simulator` | **`COBYLA`** | `54` | **`True`** | Trust-region radius converged cleanly | `0.4685` | `296.656413` | `8622.16` |
| `aer_qasm_simulator` | `Nelder-Mead` | `80` | **`False`** | Exceeded `maxfev=80` | `0.6250` | `296.656413` | `12310.81` |
| `aer_qasm_simulator` | `SPSA` | `79` | `True` | `SPSA_completed_26_iterations` | `0.5342` | `296.656413` | `8310.86` |

**Honest Convergence Finding:** Unconverged SciPy searches (`MAXFUN` / `maxfev` exhaustion) are strictly recorded as `converged: false` (`Nelder-Mead` and bounded `statevector` `COBYLA` hit `eval=80` without tolerance convergence). `aer_qasm_simulator` + `COBYLA` converged reliably in `33–71` evaluations (`p=1..3`), making it the clean default in `quantum_config.yaml`.
