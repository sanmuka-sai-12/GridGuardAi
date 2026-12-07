"""Q4 Ising Hamiltonian conversion (x_i = (1 - z_i)/2), evaluation, and reverse reconstruction."""

from quantum.ising.ising_converter import (
    evaluate_ising_energy,
    ising_to_qubo_matrix,
    qubo_to_ising,
    spins_from_bits,
    verify_qubo_ising_equivalence,
)

__all__ = [
    "qubo_to_ising",
    "ising_to_qubo_matrix",
    "evaluate_ising_energy",
    "spins_from_bits",
    "verify_qubo_ising_equivalence",
]
