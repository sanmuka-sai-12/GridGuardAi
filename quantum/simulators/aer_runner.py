"""Qiskit Aer shot simulator & exact Statevector expectation engine (Q6)."""

from __future__ import annotations

from typing import Any

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Statevector

from quantum.circuits.qaoa_circuit import QAOACircuitBundle, qiskit_bitstring_to_canonical
from quantum.core.exceptions import QAOAExecutionError
from quantum.core.models import IsingHamiltonian

SUPPORTED_SIMULATORS: tuple[str, ...] = ("aer_qasm_simulator", "statevector")


def prepare_transpiled_qaoa(
    bundle: QAOACircuitBundle,
    *,
    simulator_name: str = "aer_qasm_simulator",
) -> tuple[Any, QuantumCircuit]:
    """Compile the parameterized circuit once so classical optimizer loops remain fast."""
    if simulator_name == "statevector":
        return "statevector", bundle.statevector_circuit
    if simulator_name == "aer_qasm_simulator":
        try:
            from qiskit_aer import AerSimulator

            sim = AerSimulator(method="automatic")
        except (ImportError, OSError) as exc:
            raise QAOAExecutionError("Qiskit Aer is unavailable. Select the Statevector simulator.") from exc
        transpiled = transpile(bundle.circuit, backend=sim, optimization_level=1)
        return sim, transpiled
    raise QAOAExecutionError(
        f"Unsupported simulator_name={simulator_name!r}; expected one of {SUPPORTED_SIMULATORS}."
    )


def evaluate_ising_expectation_from_counts(
    ising: IsingHamiltonian,
    canonical_counts: dict[str, int],
) -> tuple[float, str, float]:
    """Return ``(expected_energy, best_canonical_bitstring, best_energy)`` from canonical histogram."""
    tot = sum(canonical_counts.values())
    if tot <= 0:
        raise QAOAExecutionError("Empty measurement distribution from simulator.")

    h = np.asarray(ising.linear_fields, dtype=float)
    j_mat = np.asarray(ising.quadratic_couplings, dtype=float)
    c0 = float(ising.constant_offset)

    exp_e = 0.0
    best_bits = ""
    best_e = float("inf")

    for bitstr, cnt in canonical_counts.items():
        x = np.array([1.0 if ch == "1" else 0.0 for ch in bitstr], dtype=float)
        z = 1.0 - 2.0 * x
        e_val = c0 + float(np.dot(h, z)) + float(z @ j_mat @ z)
        exp_e += (cnt / tot) * e_val
        if e_val < best_e:
            best_e = e_val
            best_bits = bitstr

    return float(exp_e), best_bits, float(best_e)


def sample_qaoa_circuit(
    bundle: QAOACircuitBundle,
    transpiled_circuit: QuantumCircuit,
    backend_obj: Any,
    ising: IsingHamiltonian,
    params: list[float] | np.ndarray,
    *,
    simulator_name: str = "aer_qasm_simulator",
    shots: int = 1024,
    seed: int = 42,
) -> dict[str, Any]:
    """Bind parameters ``[gamma..., beta...]``, simulate on Qiskit Aer / Statevector, return canonical counts."""
    reps = bundle.reps
    gammas = params[:reps]
    betas = params[reps:]
    bind_map: dict[Any, float] = {}
    for l in range(reps):
        bind_map[bundle.gamma_params[l]] = float(gammas[l])
        bind_map[bundle.beta_params[l]] = float(betas[l])

    bound_qc = transpiled_circuit.assign_parameters(bind_map, inplace=False)

    if simulator_name == "statevector":
        sv = Statevector.from_instruction(bound_qc)
        probs = sv.probabilities_dict()
        # Convert exact statevector probabilities into reproducible pseudo-counts (scaled by shots) + exact energy
        canonical_counts: dict[str, int] = {}
        exact_exp = 0.0
        best_bits = ""
        best_e = float("inf")
        h = np.asarray(ising.linear_fields, dtype=float)
        j_mat = np.asarray(ising.quadratic_couplings, dtype=float)
        c0 = float(ising.constant_offset)

        for qk_str, prob in probs.items():
            c_str = qiskit_bitstring_to_canonical(qk_str)
            cnt = int(round(float(prob) * shots))
            if cnt > 0:
                canonical_counts[c_str] = canonical_counts.get(c_str, 0) + cnt
            x = np.array([1.0 if ch == "1" else 0.0 for ch in c_str], dtype=float)
            z = 1.0 - 2.0 * x
            e_val = c0 + float(np.dot(h, z)) + float(z @ j_mat @ z)
            exact_exp += float(prob) * e_val
            if float(prob) > 1e-6 and e_val < best_e:
                best_e = e_val
                best_bits = c_str
        if not canonical_counts and probs:
            top_qk = max(probs.items(), key=lambda kv: kv[1])[0]
            canonical_counts[qiskit_bitstring_to_canonical(top_qk)] = shots
        return {
            "counts": canonical_counts,
            "expected_energy": float(exact_exp),
            "best_bitstring": best_bits,
            "best_energy": float(best_e),
            "depth": int(bound_qc.depth()),
            "gate_counts": {str(k): int(v) for k, v in bound_qc.count_ops().items()},
        }

    job = backend_obj.run(bound_qc, shots=int(shots), seed_simulator=int(seed))
    raw_counts = job.result().get_counts()
    canonical_counts = {
        qiskit_bitstring_to_canonical(qk): int(cnt) for qk, cnt in raw_counts.items() if cnt > 0
    }
    exp_e, best_bits, best_e = evaluate_ising_expectation_from_counts(ising, canonical_counts)
    return {
        "counts": canonical_counts,
        "expected_energy": float(exp_e),
        "best_bitstring": best_bits,
        "best_energy": float(best_e),
        "depth": int(bound_qc.depth()),
        "gate_counts": {str(k): int(v) for k, v in bound_qc.count_ops().items()},
    }
