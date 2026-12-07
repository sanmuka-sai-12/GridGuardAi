# Phase Q4 — Ising Hamiltonian Conversion Report

Implemented in [ising_converter.py](file:///d:/GridGuardAi/quantum/ising/ising_converter.py) (`qubo_to_ising`, `ising_to_qubo_matrix`, `evaluate_ising_energy`, `verify_qubo_ising_equivalence`).

---

## 1. Exact Transformation Equations

Given symmetric QUBO $E(x) = C_{\text{tot}} + \sum_{i} Q_{ii} x_i + \sum_{i < j} (2 Q_{ij}) x_i x_j$ with $x_i \in \{0, 1\}$, applying the spin substitution $x_i = \frac{1 - z_i}{2}$ ($z_i \in \{+1, -1\}$) yields:
$$H(z) = C_{\text{Ising}} + \sum_{i=0}^{n-1} h_i Z_i + \sum_{0 \le i < j < n} J_{ij} Z_i Z_j$$
with exact analytical coefficients:
- **Coupling Terms ($i < j$):** $J_{ij} = \frac{1}{2} Q_{ij}$
- **Local Fields:** $h_i = -\frac{1}{2} Q_{ii} - \frac{1}{2} \sum_{j \neq i} Q_{ij}$
- **Constant Offset:** $C_{\text{Ising}} = C_{\text{tot}} + \frac{1}{2}\sum_i Q_{ii} + \frac{1}{2}\sum_{i < j} Q_{ij}$

**Reverse Reconstruction ($z_i = 1 - 2 x_i$):**
$$Q_{ij} = 2 J_{ij} \;\; (i \neq j), \qquad Q_{ii} = -2 h_i - 2\sum_{j \neq i} J_{\min(i,j),\max(i,j)}, \qquad C_{\text{tot}} = C_{\text{Ising}} + \sum_i h_i + \sum_{i<j} J_{ij}$$

---

## 2. Verified Numerical Equivalence (`quantum_benchmark_results.json` & Q12 Tests)

Exhaustive $2^n$-state equivalence tests verified both forward QUBO-to-Ising and reverse Ising-to-QUBO reconstruction:

| Formulation | States Checked | Max $|E_{\text{QUBO}}(x) - H_{\text{Ising}}(z)|$ | Max Reverse $|Q - Q_{\text{rec}}|$ | Offset Diff | Verified |
| --- | :---: | :---: | :---: | :---: | :---: |
| `discrete_recovery_v1` (`6q`, `demand_spike`) | `64` (`100%`) | `3.00e-08` | `3.00e-08` | `2.00e-08` | **TRUE** |
| `discrete_recovery_8q` (`8q`, `demand_spike`) | `256` (`100%`) | `< 1e-5` | `< 1e-5` | `< 1e-5` | **TRUE** |

All `9` QUBO+Ising/QAOA tests passed, confirming zero algebraic sign or bit-ordering bugs (`qiskit_bitstring_to_canonical` flips Qiskit's little-endian `q_{n-1}..q_0` string cleanly back to `[x_0..x_{n-1}]`).
