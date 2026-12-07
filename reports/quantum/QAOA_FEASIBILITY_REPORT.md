# Phase Q7 — Bitstring Decoding & Classical Feasibility Validation Report

Implemented in [bitstring_decoder.py](file:///d:/GridGuardAi/quantum/decoders/bitstring_decoder.py) and [classical_validator.py](file:///d:/GridGuardAi/quantum/validation/classical_validator.py), integrated directly with the untouched `DT-6` 24-hour AC Newton-Raphson validator [schedule_validator.py](file:///d:/GridGuardAi/digital_twin/validation/schedule_validator.py).

---

## 1. Two-Gate Validation Pipeline

Every sampled QAOA candidate bitstring undergoes **two mandatory gates** before acceptance:
1. **Gate 1 — Discrete QUBO Validity Check:** Rejects any candidate selecting an unavailable/failed asset (`battery_available=False`, `diesel_cap_ratio=0`), invalid length/alphabet, or violating load restoration tier precedence (`Critical -> Tier-1 Commercial -> Tier-2 Deferrable`) with `REJECTED_QUBO_CONSTRAINT`.
2. **Gate 2 — Physical Dispatch + 24h AC Newton-Raphson Power Flow (`validate_dispatch_schedule`):** Maps the surviving binary vector (`commit_diesel`, `activate_bess_discharge`, `restore_critical_feeder`, `restore_noncrit_commercial`, `restore_noncrit_deferrable`, `curtail_surplus_pv`) onto a concrete 24-hour dispatch profile and solves balanced AC power flow for all `24` hours across all `15` buses and `13` lines of `SimBench LV1.101`.

---

## 2. Empirical Proof That Low QUBO Energy Does Not Guarantee AC Feasibility

Measured directly across scenarios in `test_classical_validator_rejects_grid_overload_even_with_low_qubo_energy` and [quantum_benchmark_results.json](file:///d:/GridGuardAi/reports/quantum/quantum_benchmark_results.json):

| Scenario | Low-Energy QUBO Top Bitstring | QUBO Penalty Valid | Independent 24h AC NR Result | Feasible Candidate Selected by Hybrid Gate | Validated Trafo Loading (%) |
| --- | :---: | :---: | --- | :---: | :---: |
| `solar_collapse` | `011110` | `True` | **REJECTED** (`101.493%` trafo overload) | **`111110`** (`commit_diesel=1`) | **`93.852%`** (`VALIDATED_FEASIBLE`) |
| `wind_failure` | `011110` | `True` | **VALIDATED** (`97.003%` trafo loading) | **`011110`** | **`97.003%`** (`VALIDATED_FEASIBLE`) |
| `demand_spike` | `011110` | `True` | **REJECTED** (`132.724%` trafo overload) | **`011101`** (shed T2 deferrable + PV guard) | **`93.640%`** (`VALIDATED_FEASIBLE`) |
| `battery_failure` | `001110` | `True` | **REJECTED** (`101.493%` trafo overload) | **`101111`** (`commit_diesel=1`) | **`94.533%`** (`VALIDATED_FEASIBLE`) |
| `multi_disturbance` | `001110` | `True` | **REJECTED** (`136.689%` trafo overload) | **`101110`** (`commit_diesel=1`) | **`99.738%`** (`VALIDATED_FEASIBLE`) |
| `line_outage` | `011110` | `True` | **REJECTED** (`LV1.101 Bus 1` radial islanding) | `None` (`infeasible_all` -> honest failure!) | N/A |

**Key Architectural Conclusion:** On 4 of the 5 physically feasible disturbance scenarios (`solar_collapse`, `demand_spike`, `battery_failure`, `multi_disturbance`), the unconstrained lowest-energy QUBO ground state (`011110`/`001110`) **violated AC substation transformer thermal bounds** (`101.49%`–`136.69%`), and the classical AC validation layer safely filtered it out and promoted the lowest-cost **AC-feasible** candidate (`50%`–`80%` feasible candidate pool rate across feasible disturbances).
