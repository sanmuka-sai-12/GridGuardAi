"""Exact QUBO <-> Ising Hamiltonian algebraic transformation and energy verification (Q4)."""

from __future__ import annotations

from typing import Any

import numpy as np

from quantum.core.exceptions import QUBOFormulationError
from quantum.core.models import IsingHamiltonian, QUBOMatrixModel


def spins_from_bits(bits: list[int] | np.ndarray) -> np.ndarray:
    """Convert binary x_i in {0, 1} to Ising spin z_i = 1 - 2*x_i in {+1, -1}."""
    xv = np.asarray(bits, dtype=float)
    return 1.0 - 2.0 * xv


def qubo_to_ising(qubo: QUBOMatrixModel) -> IsingHamiltonian:
    """Convert symmetric QUBO Q_total x + offset into H = C + sum_i h_i Z_i + sum_{i<j} J_ij Z_i Z_j."""
    n = qubo.num_variables
    q_raw = np.asarray(qubo.q_matrix, dtype=float)
    # Symmetrize cleanly in case external callers pass asymmetric representations: E(x) = x^T Q x
    q_sym = 0.5 * (q_raw + q_raw.T)

    total_offset = float(qubo.constant_offset + qubo.penalty_offset)
    diag = np.diag(q_sym)

    # Constant offset: C0 + 0.5 * sum_i Q_ii + 0.5 * sum_{i<j} Q_ij
    upper_sum = float(np.sum(np.triu(q_sym, k=1)))
    c_ising = total_offset + 0.5 * float(np.sum(diag)) + 0.5 * upper_sum

    # Local fields h_i = -0.5 * Q_ii - 0.5 * sum_{j != i} Q_ij
    row_offdiag_sum = np.sum(q_sym, axis=1) - diag
    h_vec = -0.5 * diag - 0.5 * row_offdiag_sum

    # Upper-triangular Ising couplings J_ij = 0.5 * Q_ij (i < j)
    j_mat = np.zeros((n, n), dtype=float)
    for i in range(n):
        for j in range(i + 1, n):
            j_mat[i, j] = 0.5 * float(q_sym[i, j])

    return IsingHamiltonian(
        problem_id=qubo.problem_id,
        scenario_id=qubo.scenario_id,
        num_qubits=n,
        constant_offset=round(c_ising, 8),
        linear_fields=[round(float(h), 8) for h in h_vec],
        quadratic_couplings=[[round(float(val), 8) for val in row] for row in j_mat],
        metadata={
            "transformation": "x_i = (1 - z_i) / 2",
            "max_abs_h": round(float(np.max(np.abs(h_vec))) if n > 0 else 0.0, 6),
            "max_abs_J": round(float(np.max(np.abs(j_mat))) if n > 0 else 0.0, 6),
            "nonzero_couplings": int(np.count_nonzero(np.abs(j_mat) > 1e-9)),
        },
    )


def evaluate_ising_energy(ising: IsingHamiltonian, z_spins: list[float] | np.ndarray) -> float:
    """Compute H(z) = C + sum_i h_i z_i + sum_{i<j} J_ij z_i z_j for z_i in {+1, -1}."""
    z = np.asarray(z_spins, dtype=float)
    if z.shape != (ising.num_qubits,):
        raise QUBOFormulationError(f"Expected spin vector of length {ising.num_qubits}, got {z.shape}")
    h = np.asarray(ising.linear_fields, dtype=float)
    j_mat = np.asarray(ising.quadratic_couplings, dtype=float)
    return float(ising.constant_offset + np.dot(h, z) + float(z @ j_mat @ z))


def ising_to_qubo_matrix(ising: IsingHamiltonian) -> tuple[np.ndarray, float]:
    """Invert H(z) -> (Q_sym, offset) under z_i = 1 - 2 x_i for verification & unit tests."""
    n = ising.num_qubits
    h = np.asarray(ising.linear_fields, dtype=float)
    j_upper = np.asarray(ising.quadratic_couplings, dtype=float)

    # z_i z_j = 1 - 2 x_i - 2 x_j + 4 x_i x_j
    c_rec = float(ising.constant_offset) + float(np.sum(h)) + float(np.sum(j_upper))
    q_rec = np.zeros((n, n), dtype=float)

    for i in range(n):
        j_sum_i = float(np.sum(j_upper[i, i + 1 :])) + float(np.sum(j_upper[:i, i]))
        q_rec[i, i] = -2.0 * float(h[i]) - 2.0 * j_sum_i
        for j in range(i + 1, n):
            coeff = 2.0 * float(j_upper[i, j])
            q_rec[i, j] = coeff
            q_rec[j, i] = coeff
    return q_rec, c_rec


def verify_qubo_ising_equivalence(qubo: QUBOMatrixModel, ising: IsingHamiltonian) -> dict[str, Any]:
    """Exhaustively (n<=12) or randomly check |E_qubo(x) - H_ising(z)| < 1e-6."""
    n = qubo.num_variables
    q_mat = np.asarray(qubo.q_matrix, dtype=float)
    offset = qubo.constant_offset + qubo.penalty_offset

    if n <= 12:
        states = range(1 << n)
        max_err = 0.0
        checked = 0
        for s in states:
            x = np.array([(s >> (n - 1 - k)) & 1 for k in range(n)], dtype=float)
            z = spins_from_bits(x)
            e_q = float(x @ q_mat @ x) + offset
            e_i = evaluate_ising_energy(ising, z)
            max_err = max(max_err, abs(e_q - e_i))
            checked += 1
    else:
        rng = np.random.default_rng(42)
        max_err = 0.0
        checked = 256
        for _ in range(checked):
            x = rng.integers(0, 2, size=n).astype(float)
            z = spins_from_bits(x)
            e_q = float(x @ q_mat @ x) + offset
            e_i = evaluate_ising_energy(ising, z)
            max_err = max(max_err, abs(e_q - e_i))

    # Also verify exact reverse mapping
    q_rec, c_rec = ising_to_qubo_matrix(ising)
    q_diff = float(np.max(np.abs(q_mat - q_rec)))
    c_diff = abs(offset - c_rec)
    return {
        "states_checked": checked,
        "max_energy_diff": float(max_err),
        "max_reverse_q_diff": q_diff,
        "reverse_offset_diff": float(c_diff),
        "equivalent": bool(max_err < 1e-5 and q_diff < 1e-5),
    }
