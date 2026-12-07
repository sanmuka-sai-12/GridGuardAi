"""Classical QUBO reference solvers: exact state enumeration and deterministic simulated annealing."""

from __future__ import annotations

import math
import time

import numpy as np

from quantum.core.exceptions import QUBOFormulationError
from quantum.core.models import ClassicalQUBOSolution, QUBOMatrixModel
from quantum.qubo.qubo_builder import evaluate_qubo_components


def bits_to_bitstring(bits: list[int] | np.ndarray) -> str:
    """Canonical bitstring ordering: index 0 at position 0 ('b0 b1 ... b_{n-1}')."""
    return "".join(str(int(b)) for b in bits)


def bitstring_to_bits(bitstring: str) -> list[int]:
    return [int(ch) for ch in bitstring]


def solve_qubo_exact(qubo: QUBOMatrixModel) -> ClassicalQUBOSolution:
    """Guaranteed global minimum of x^T Q x via vectorized enumeration (for n <= 16)."""
    n = qubo.num_variables
    if n > 16:
        raise QUBOFormulationError(f"Exact QUBO enumeration capped at n<=16 variables; got {n}.")
    t0 = time.perf_counter()
    q_mat = np.asarray(qubo.q_matrix, dtype=float)
    q_obj = np.asarray(qubo.q_objective, dtype=float)
    q_pen = np.asarray(qubo.q_penalty, dtype=float)

    n_states = 1 << n
    ints = np.arange(n_states, dtype=np.int64)[:, None]
    shifts = np.arange(n - 1, -1, -1, dtype=np.int64)[None, :]
    bits = ((ints >> shifts) & 1).astype(float)

    # Evaluate quadratic form x^T Q x row-wise efficiently
    totals = np.einsum("si,ij,sj->s", bits, q_mat, bits) + qubo.constant_offset + qubo.penalty_offset
    best_idx = int(np.argmin(totals))
    best_bits = [int(b) for b in bits[best_idx]]

    ev = evaluate_qubo_components(qubo, best_bits)
    return ClassicalQUBOSolution(
        method="exact_enumeration",
        num_variables=n,
        best_bitstring=bits_to_bitstring(best_bits),
        best_binary_vector=best_bits,
        best_qubo_total_energy=ev["qubo_total_energy"],
        best_qubo_objective_value=ev["qubo_objective_value"],
        best_penalty_violation=ev["qubo_penalty_violation"],
        runtime_seconds=round(time.perf_counter() - t0, 5),
        states_evaluated=n_states,
    )


def solve_qubo_simulated_annealing(
    qubo: QUBOMatrixModel,
    *,
    num_reads: int = 40,
    sweeps: int = 80,
    seed: int = 42,
) -> ClassicalQUBOSolution:
    """Deterministic classical Simulated Annealing QUBO baseline for comparison at scale."""
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    n = qubo.num_variables
    q_mat = np.asarray(qubo.q_matrix, dtype=float)
    offset = qubo.constant_offset + qubo.penalty_offset

    # Adaptive temperature schedule relative to matrix magnitude
    max_diag = max(float(np.max(np.abs(q_mat))), 1.0)
    t_init = 2.0 * max_diag
    t_final = 0.05

    best_x: np.ndarray | None = None
    best_e = float("inf")
    evals = 0

    for _ in range(num_reads):
        x = rng.integers(0, 2, size=n).astype(float)
        cur_e = float(x @ q_mat @ x) + offset
        evals += 1
        for step in range(sweeps):
            temp = t_init * ((t_final / t_init) ** (step / max(sweeps - 1, 1)))
            for i in range(n):
                cand = x.copy()
                cand[i] = 1.0 - cand[i]
                cand_e = float(cand @ q_mat @ cand) + offset
                evals += 1
                delta = cand_e - cur_e
                if delta <= 0.0 or rng.random() < math.exp(-delta / max(temp, 1e-9)):
                    x = cand
                    cur_e = cand_e
                    if cur_e < best_e:
                        best_e = cur_e
                        best_x = x.copy()

    if best_x is None:
        best_x = np.zeros(n, dtype=float)
    best_bits = [int(b) for b in best_x]
    ev = evaluate_qubo_components(qubo, best_bits)
    return ClassicalQUBOSolution(
        method="simulated_annealing",
        num_variables=n,
        best_bitstring=bits_to_bitstring(best_bits),
        best_binary_vector=best_bits,
        best_qubo_total_energy=ev["qubo_total_energy"],
        best_qubo_objective_value=ev["qubo_objective_value"],
        best_penalty_violation=ev["qubo_penalty_violation"],
        runtime_seconds=round(time.perf_counter() - t0, 5),
        states_evaluated=evals,
    )
