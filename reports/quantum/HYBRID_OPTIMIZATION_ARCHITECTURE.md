# Phase Q8 — Hybrid Quantum-Classical Optimization Architecture

Implemented in [hybrid_optimizer.py](file:///d:/GridGuardAi/quantum/services/hybrid_optimizer.py) (`run_hybrid_quantum_optimization`) and integrated into [backend/routers/quantum.py](file:///d:/GridGuardAi/backend/routers/quantum.py).

---

## 1. Execution Sequence

```mermaid
flowchart TD
    S["1. Load DT-4 Scenario + M0-M11 ML Forecast + LV1.101 DT"] --> MILP["2. Solve Classical MILP Baseline (Pyomo + HiGHS)"]
    S --> QUBO["3. Formulate Discrete QUBO + Solve Exact/SA Reference"]
    QUBO --> ISING["4. Map QUBO -> Ising Hamiltonian (h_i, J_ij, C)"]
    ISING --> QAOA["5. Run QAOA on Qiskit Aer / Statevector"]
    QAOA -->|"Execution Error / Timeout"| FB["Explicit classical_milp_fallback"]
    QAOA -->|"Measurement Histogram"| DEC["6. Decode Top-K Bitstring Candidates"]
    DEC --> AC["7. Run 24h Continuous Dispatch + AC NR PF Validator"]
    AC -->|"Best AC-Feasible Exists"| WIN["8. Select Best Feasible Hybrid Candidate"]
    AC -->|"Zero Feasible Candidates"| CHK{"MILP Feasible?"}
    CHK -->|Yes| FB
    CHK -->|No| INF["Report Explicit infeasible_all"]
    WIN --> DB["9. Persist Record in gridguard.quantum_experiments"]
    FB --> DB
    INF --> DB
```

---

## 2. Explicit Source & Fallback Provenance

The hybrid orchestrator (`QuantumExperimentRecord`) enforces transparent source attribution via `source_selected`:
- `qaoa_validated_feasible`: At least one QAOA-sampled candidate bitstring survived QUBO penalty rules **and** passed full 24-hour AC Newton-Raphson power-flow feasibility (`grid_feasible: true`).
- `classical_milp_fallback`: QAOA raised an execution/simulator/timeout error OR zero QAOA candidates passed AC feasibility validation (`simulate_qaoa_failure` hook verified in unit tests), while the `DT-5` MILP reference succeeded. **Never presented as a QAOA success.**
- `infeasible_all`: Neither QAOA candidates nor MILP could establish physical AC grid feasibility (observed honestly on `line_outage` due to physical radial islanding of `LV1.101 Bus 1`).
