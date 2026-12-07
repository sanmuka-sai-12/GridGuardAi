# Phase Q6 — Quantum Simulator Execution Results Report

Executed via [aer_runner.py](file:///d:/GridGuardAi/quantum/simulators/aer_runner.py) using **Qiskit `2.6.3` + Qiskit Aer `0.18.4`** (`AerSimulator` QASM shot simulator & exact `Statevector`).  
**Important:** All runs below executed strictly on local CPU simulation (`is_real_quantum_hardware: false`). No physical QPU execution or hardware speedup is claimed.

---

## 1. Shot-Count & Depth Matrix (`demand_spike`, `6` Qubits, `COBYLA`, `seed=42`)

Exact Global QUBO Minimum = `296.656413` (`011110`):

| Depth ($p$) | Shots | Transpiled Depth | Evals | Converged | Runtime (s) | Sampled Best Bitstring | Best QUBO Energy | Expected Energy $\langle H \rangle$ | QUBO Energy Gap (%) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `1` | `512` | `11` | `32` | `True` | `0.1654` | `011110` | `296.656413` | `5579.83` | `0.0%` |
| `1` | `1024` | `11` | `33` | `True` | `0.2325` | `011110` | `296.656413` | `5223.12` | `0.0%` |
| `1` | `2048` | `11` | `34` | `True` | `0.3589` | `011110` | `296.656413` | `5374.70` | `0.0%` |
| `2` | `512` | `18` | `39` | `True` | `0.2375` | `011110` | `296.656413` | `11081.31` | `0.0%` |
| `2` | `1024` | `18` | `54` | `True` | `0.4088` | `011110` | `296.656413` | `8622.16` | `0.0%` |
| `2` | `2048` | `18` | `58` | `True` | `0.6700` | `011110` | `296.656413` | `7651.48` | `0.0%` |
| `3` | `512` | `25` | `59` | `True` | `0.3991` | `011110` | `296.656413` | `6740.72` | `0.0%` |
| `3` | `1024` | `25` | `71` | `True` | `0.5845` | `011110` | `296.656413` | `5365.24` | `0.0%` |
| `3` | `2048` | `25` | `69` | `True` | `0.8308` | `011110` | `296.656413` | `4321.54` | `0.0%` |

---

## 2. Qubit Scaling & Memory Profile (`6` → `12` Qubits, `p=2`, `1024` shots)

| Problem Variant | Qubits ($n$) | Hilbert States ($2^n$) | Circuit Depth | Exact Runtime (s) | QAOA Runtime (s) | Exact Energy | QAOA Best Energy | QUBO Gap (%) | Process RSS (MB) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `discrete_recovery_v1` | `6` | `64` | `18` | `0.00014` | `0.4106` | `296.6564` | `296.6564` | `0.0%` | `462.93` |
| `discrete_recovery_8q` | `8` | `256` | `12` | `0.00032` | `0.4225` | `302.3387` | `302.3387` | `0.0%` | `463.15` |
| `discrete_recovery_10q` | `10` | `1,024` | `12` | `0.00052` | `0.7643` | `294.1878` | `294.1878` | `0.0%` | `463.59` |
| `discrete_recovery_12q` | `12` | `4,096` | `12` | `0.00187` | `0.7894` | `-5794.1627` | `-5794.1627` | `0.0%` | `464.13` |

*(Note: `discrete_recovery_12q` carries an additional uncompensated reliability bonus term on `restore_critical_w1` that shifts its QUBO constant scale to `-5794.1627`; both exact and QAOA optimize the identical Hamiltonian with `0.0%` energy gap. Above `14` qubits is capped cleanly in `quantum_config.yaml` via `max_local_simulation_qubits=14` to protect local workstation memory.)*
