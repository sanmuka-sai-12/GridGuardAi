"""Qiskit 2.x QAOA parameterized circuit construction with normalized phase angles (Q5)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit import ParameterVector

from quantum.core.exceptions import QAOAExecutionError
from quantum.core.models import IsingHamiltonian


@dataclass
class QAOACircuitBundle:
    circuit: QuantumCircuit
    statevector_circuit: QuantumCircuit
    gamma_params: ParameterVector
    beta_params: ParameterVector
    num_qubits: int
    reps: int
    hamiltonian_angle_scale: float


def qiskit_bitstring_to_canonical(qiskit_bitstring: str) -> str:
    """Convert Qiskit little-endian measurement string (q_{n-1}..q_0) to canonical index string (x_0..x_{n-1})."""
    return qiskit_bitstring.strip()[::-1]


def build_qaoa_ansatz(
    ising: IsingHamiltonian,
    *,
    reps: int = 2,
) -> QAOACircuitBundle:
    """Construct alternating Cost-Ising & X-Mixer QAOA layers for ``ising`` (Q5)."""
    n = ising.num_qubits
    if n < 1:
        raise QAOAExecutionError(f"QAOA requires num_qubits >= 1, got {n}.")
    if reps < 1 or reps > 10:
        raise QAOAExecutionError(f"Unsupported QAOA depth reps={reps}; expected 1..10.")

    h = np.asarray(ising.linear_fields, dtype=float)
    j_mat = np.asarray(ising.quadratic_couplings, dtype=float)

    # Normalize rotation coefficients so dimensionless gamma parameters operate cleanly in [-pi, pi]
    max_coeff = max(
        float(np.max(np.abs(h))) if n > 0 else 0.0,
        float(np.max(np.abs(j_mat))) if n > 0 else 0.0,
        1.0,
    )

    gamma = ParameterVector("gamma", reps)
    beta = ParameterVector("beta", reps)

    qc = QuantumCircuit(n, name=f"GridGuard_QAOA_p{reps}")
    # Step 1: Equal superposition initial state |+>^n
    qc.h(range(n))

    for layer in range(reps):
        g_l = gamma[layer]
        b_l = beta[layer]

        # Step 2: Cost Hamiltonian unitary exp(-i * gamma * H_scaled)
        for i in range(n):
            if abs(h[i]) > 1e-12:
                qc.rz(2.0 * (float(h[i]) / max_coeff) * g_l, i)
        for i in range(n):
            for j in range(i + 1, n):
                if abs(j_mat[i, j]) > 1e-12:
                    qc.rzz(2.0 * (float(j_mat[i, j]) / max_coeff) * g_l, i, j)

        # Step 3: Standard X Mixer unitary exp(-i * beta * sum_i X_i)
        for i in range(n):
            qc.rx(2.0 * b_l, i)

    sv_qc = qc.copy()
    # Step 5: Z-basis computational measurements on all qubits
    qc.measure_all()

    return QAOACircuitBundle(
        circuit=qc,
        statevector_circuit=sv_qc,
        gamma_params=gamma,
        beta_params=beta,
        num_qubits=n,
        reps=reps,
        hamiltonian_angle_scale=float(max_coeff),
    )
