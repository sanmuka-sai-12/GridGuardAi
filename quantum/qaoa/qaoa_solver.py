"""Variational QAOA execution with COBYLA, Nelder-Mead, and deterministic SPSA (Q5 & Q6)."""

from __future__ import annotations

import time
from importlib.metadata import version
from typing import Any

import numpy as np
import qiskit
from scipy.optimize import minimize

from quantum.circuits import build_qaoa_ansatz
from quantum.core.config_loader import QuantumConfig, load_quantum_config
from quantum.core.exceptions import QAOAExecutionError
from quantum.core.models import IsingHamiltonian, QAOAExecutionResult
from quantum.simulators import prepare_transpiled_qaoa, sample_qaoa_circuit

SUPPORTED_OPTIMIZERS: tuple[str, ...] = ("COBYLA", "Nelder-Mead", "SPSA")


def _default_initial_angles(reps: int) -> np.ndarray:
    """Linearly ramping adiabatic-inspired QAOA initialization (gamma in [0.4..0.8], beta in [0.6..0.2])."""
    gammas = np.linspace(0.45, 0.85, reps)
    betas = np.linspace(0.65, 0.25, reps)
    return np.concatenate([gammas, betas])


def _run_spsa(
    obj_fn,
    x0: np.ndarray,
    *,
    max_evals: int,
    seed: int,
) -> tuple[np.ndarray, float, bool, str]:
    rng = np.random.default_rng(seed)
    theta = x0.astype(float).copy()
    n_p = len(theta)
    a = 0.25
    c = 0.15
    alpha = 0.602
    gamma_exp = 0.101
    big_a = 10.0

    best_theta = theta.copy()
    best_val = float(obj_fn(theta))
    iters = max(1, (max_evals - 1) // 3)

    for k in range(iters):
        ak = a / ((k + 1.0 + big_a) ** alpha)
        ck = c / ((k + 1.0) ** gamma_exp)
        delta = rng.choice([-1.0, 1.0], size=n_p)
        f_plus = float(obj_fn(theta + ck * delta))
        f_minus = float(obj_fn(theta - ck * delta))
        grad = (f_plus - f_minus) / (2.0 * ck * delta)
        theta = theta - ak * grad
        cur_val = float(obj_fn(theta))
        if cur_val < best_val:
            best_val = cur_val
            best_theta = theta.copy()

    return best_theta, best_val, True, f"SPSA_completed_{iters}_iterations"


def run_qaoa_optimization(
    ising: IsingHamiltonian,
    *,
    reps: int = 2,
    shots: int = 1024,
    simulator_name: str = "aer_qasm_simulator",
    optimizer_name: str = "COBYLA",
    max_evals: int | None = None,
    seed: int = 42,
    timeout_seconds: float | None = None,
    initial_params: list[float] | None = None,
    cfg: QuantumConfig | None = None,
) -> QAOAExecutionResult:
    """Execute QAOA depth ``reps`` on ``ising`` using local Aer/Statevector simulator."""
    cfg = cfg or load_quantum_config()
    if optimizer_name not in SUPPORTED_OPTIMIZERS:
        raise QAOAExecutionError(
            f"Unsupported optimizer {optimizer_name!r}; expected one of {SUPPORTED_OPTIMIZERS}."
        )
    if ising.num_qubits > cfg.max_local_simulation_qubits:
        raise QAOAExecutionError(
            f"Qubit count {ising.num_qubits} exceeds max_local_simulation_qubits={cfg.max_local_simulation_qubits}."
        )

    budget = int(max_evals or cfg.max_optimizer_evals)
    t_lim = float(timeout_seconds or cfg.solver_timeout_seconds)

    bundle = build_qaoa_ansatz(ising, reps=reps)
    backend_obj, compiled_qc = prepare_transpiled_qaoa(bundle, simulator_name=simulator_name)

    if initial_params is not None:
        if len(initial_params) != 2 * reps:
            raise QAOAExecutionError(f"Expected {2 * reps} initial parameters, got {len(initial_params)}.")
        x0 = np.asarray(initial_params, dtype=float)
    else:
        x0 = _default_initial_angles(reps)

    eval_count = 0
    t0 = time.perf_counter()

    def _objective(theta: np.ndarray) -> float:
        nonlocal eval_count
        if (time.perf_counter() - t0) > t_lim:
            raise QAOAExecutionError(f"QAOA optimization timed out after {t_lim:.2f}s.")
        eval_count += 1
        out = sample_qaoa_circuit(
            bundle,
            compiled_qc,
            backend_obj,
            ising,
            theta,
            simulator_name=simulator_name,
            shots=shots,
            seed=seed,
        )
        return float(out["expected_energy"])

    if optimizer_name == "SPSA":
        opt_theta, _, converged, status_msg = _run_spsa(_objective, x0, max_evals=budget, seed=seed)
    else:
        opt_kwargs = {"maxfev": budget} if optimizer_name == "Nelder-Mead" else {"maxiter": budget}
        res = minimize(
            _objective,
            x0,
            method=optimizer_name,
            options=opt_kwargs,
        )
        opt_theta = np.asarray(res.x, dtype=float)
        converged = bool(getattr(res, "success", False))
        status_msg = str(getattr(res, "message", f"{optimizer_name}_done")).strip()

    # Final reproducible measurement shot sampling at optimized angles (doubles shots cleanly on final readout or uses exact shots)
    final_sample = sample_qaoa_circuit(
        bundle,
        compiled_qc,
        backend_obj,
        ising,
        opt_theta,
        simulator_name=simulator_name,
        shots=shots,
        seed=seed,
    )
    elapsed = time.perf_counter() - t0

    return QAOAExecutionResult(
        problem_id=ising.problem_id,
        scenario_id=ising.scenario_id,
        num_qubits=ising.num_qubits,
        reps=reps,
        simulator_name=simulator_name,
        backend_type="statevector" if simulator_name == "statevector" else "local_simulator",
        optimizer_name=optimizer_name,
        shots=shots,
        seed=seed,
        initial_params=[round(float(x), 6) for x in x0],
        optimized_params=[round(float(x), 6) for x in opt_theta],
        objective_evals=int(eval_count),
        converged=bool(converged),
        optimizer_status=status_msg,
        runtime_seconds=round(elapsed, 4),
        circuit_depth=int(final_sample["depth"]),
        gate_counts=final_sample["gate_counts"],
        expected_ising_energy=round(float(final_sample["expected_energy"]), 6),
        best_bitstring=str(final_sample["best_bitstring"]),
        best_qubo_energy=round(float(final_sample["best_energy"]), 6),
        measurement_counts=dict(sorted(final_sample["counts"].items(), key=lambda kv: -kv[1])),
        software_versions={
            "qiskit": str(qiskit.__version__),
            "qiskit_aer": version("qiskit-aer") if simulator_name == "aer_qasm_simulator" else "not used",
        },
        hardware_metadata={
            "is_real_quantum_hardware": False,
            "simulation_note": "Executed on classical CPU simulator; never claims physical QPU speedup.",
        },
    )
