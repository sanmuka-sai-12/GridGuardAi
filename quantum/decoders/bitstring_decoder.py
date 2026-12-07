"""Decode QAOA measurement bitstrings into GridGuardAI discrete recovery decisions (Q7)."""

from __future__ import annotations

from typing import Any

from quantum.core.exceptions import QUBOFormulationError
from quantum.core.models import DecodedCandidate, QUBOMatrixModel
from quantum.qubo.qubo_builder import evaluate_qubo_components


def decode_bitstring_to_decisions(
    qubo: QUBOMatrixModel,
    bitstring: str,
    *,
    sample_count: int = 1,
    total_shots: int = 1,
) -> DecodedCandidate:
    """Convert canonical bitstring ('x_0..x_{n-1}') into labeled decision vector + QUBO eval."""
    cleaned = bitstring.strip()
    if len(cleaned) != qubo.num_variables or any(c not in ("0", "1") for c in cleaned):
        raise QUBOFormulationError(
            f"Invalid bitstring {bitstring!r}; expected {qubo.num_variables} binary digits ('0'/'1')."
        )
    bits = [int(c) for c in cleaned]
    decision_map = {v.name: bits[v.index] for v in qubo.variables}
    ev = evaluate_qubo_components(qubo, bits)
    prob = float(sample_count) / max(int(total_shots), 1)
    return DecodedCandidate(
        bitstring=cleaned,
        binary_vector=bits,
        decision_map=decision_map,
        sample_count=int(sample_count),
        sample_probability=round(prob, 6),
        qubo_total_energy=ev["qubo_total_energy"],
        qubo_objective_value=ev["qubo_objective_value"],
        qubo_penalty_violation=ev["qubo_penalty_violation"],
        is_qubo_constraint_valid=ev["is_qubo_constraint_valid"],
        penalty_reasons=list(ev["penalty_reasons"]),
    )


def extract_top_candidates(
    qubo: QUBOMatrixModel,
    measurement_counts: dict[str, int],
    *,
    max_candidates: int = 8,
) -> list[DecodedCandidate]:
    """Decode measured histogram and sort candidate pool by QUBO energy & sampling weight."""
    total_shots = max(sum(measurement_counts.values()), 1)
    decoded: list[DecodedCandidate] = []
    for bitstr, cnt in measurement_counts.items():
        if len(bitstr.strip()) != qubo.num_variables:
            continue
        decoded.append(
            decode_bitstring_to_decisions(
                qubo,
                bitstr,
                sample_count=int(cnt),
                total_shots=total_shots,
            )
        )
    # Sort valid-first and lowest QUBO total energy, breaking ties by highest shot frequency
    decoded.sort(key=lambda c: (not c.is_qubo_constraint_valid, c.qubo_total_energy, -c.sample_count))
    return decoded[:max_candidates]
