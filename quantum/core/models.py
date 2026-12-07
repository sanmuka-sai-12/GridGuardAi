"""Typed dataclasses for QUBO, Ising, QAOA execution, Decoding, and Hybrid Benchmarks."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class QuantumVariableSpec:
    index: int
    name: str
    category: str  # 'generator_commit' | 'storage_action' | 'load_restoration' | 'curtailment'
    window_index: int
    window_hours: tuple[int, int]
    description: str
    capacity_kw: float
    available: bool = True


@dataclass
class QUBOMatrixModel:
    problem_id: str
    scenario_id: str
    num_variables: int
    variables: list[QuantumVariableSpec]
    q_matrix: list[list[float]]            # Total QUBO matrix Q = Q_obj + Q_pen (upper/symmetric canonicalized)
    q_objective: list[list[float]]         # Pure operational objective matrix (without penalties)
    q_penalty: list[list[float]]           # Pure penalty matrix
    constant_offset: float                 # Operational constant baseline (e.g., full-unserved VOLL baseline before restoration)
    penalty_offset: float                  # Constant offset from quadratic penalty expansions
    penalty_weights: dict[str, float]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class IsingHamiltonian:
    problem_id: str
    scenario_id: str
    num_qubits: int
    constant_offset: float
    linear_fields: list[float]             # h_i for Z_i
    quadratic_couplings: list[list[float]] # J_{ij} upper-triangular couplings (i < j) for Z_i Z_j
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QAOAExecutionResult:
    problem_id: str
    scenario_id: str
    num_qubits: int
    reps: int
    simulator_name: str
    backend_type: str                      # 'local_simulator' | 'statevector' | 'hardware_provider'
    optimizer_name: str
    shots: int
    seed: int
    initial_params: list[float]
    optimized_params: list[float]
    objective_evals: int
    converged: bool
    optimizer_status: str
    runtime_seconds: float
    circuit_depth: int
    gate_counts: dict[str, int]
    expected_ising_energy: float
    best_bitstring: str
    best_qubo_energy: float
    measurement_counts: dict[str, int]
    software_versions: dict[str, str] = field(default_factory=dict)
    hardware_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DecodedCandidate:
    bitstring: str
    binary_vector: list[int]
    decision_map: dict[str, int]
    sample_count: int
    sample_probability: float
    qubo_total_energy: float
    qubo_objective_value: float
    qubo_penalty_violation: float
    is_qubo_constraint_valid: bool
    penalty_reasons: list[str]
    true_operating_cost: float | None = None
    unserved_kwh: float | None = None
    critical_served_pct: float | None = None
    validation_status: str = "NOT_VALIDATED"
    grid_feasible: bool = False
    max_trafo_pct: float | None = None
    min_v_pu: float | None = None
    ac_losses_kwh: float | None = None
    validation_failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ClassicalQUBOSolution:
    method: str                            # 'exact_enumeration' | 'simulated_annealing'
    num_variables: int
    best_bitstring: str
    best_binary_vector: list[int]
    best_qubo_total_energy: float
    best_qubo_objective_value: float
    best_penalty_violation: float
    runtime_seconds: float
    states_evaluated: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QuantumExperimentRecord:
    experiment_id: str
    scenario_id: str
    problem_id: str
    num_qubits: int
    source_selected: str                   # 'qaoa_validated_feasible' | 'classical_milp_fallback' | 'infeasible_all'
    fallback_used: bool
    fallback_reason: str | None
    milp_reference: dict[str, Any]
    classical_qubo: dict[str, Any]
    qaoa_result: dict[str, Any]
    candidates: list[dict[str, Any]]
    best_feasible_candidate: dict[str, Any] | None
    comparison_metrics: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
