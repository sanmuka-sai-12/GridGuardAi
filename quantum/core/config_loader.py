"""YAML configuration loader for quantum optimization subsystem."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from quantum.core.exceptions import QuantumOptimizationError


@dataclass(frozen=True)
class QuantumConfig:
    project_root: Path
    project_version: str
    default_problem_id: str
    default_framework: str
    default_simulator: str
    default_optimizer: str
    default_reps: int
    default_shots: int
    default_seed: int
    max_local_simulation_qubits: int
    max_optimizer_evals: int
    solver_timeout_seconds: float
    penalties: dict[str, float]
    recovery_tier_shares: dict[str, float]
    hardware: dict[str, Any]


def load_quantum_config(project_root: Path | None = None) -> QuantumConfig:
    root = project_root or Path(__file__).resolve().parents[2]
    cfg_path = root / "quantum" / "config" / "quantum_config.yaml"
    if not cfg_path.exists():
        raise QuantumOptimizationError(f"Missing quantum config: {cfg_path}")
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    return QuantumConfig(
        project_root=root,
        project_version=str(raw["project_version"]),
        default_problem_id=str(raw["default_problem_id"]),
        default_framework=str(raw["default_framework"]),
        default_simulator=str(raw["default_simulator"]),
        default_optimizer=str(raw["default_optimizer"]),
        default_reps=int(raw["default_reps"]),
        default_shots=int(raw["default_shots"]),
        default_seed=int(raw["default_seed"]),
        max_local_simulation_qubits=int(raw["max_local_simulation_qubits"]),
        max_optimizer_evals=int(raw["max_optimizer_evals"]),
        solver_timeout_seconds=float(raw["solver_timeout_seconds"]),
        penalties={str(k): float(v) for k, v in raw["penalties"].items()},
        recovery_tier_shares={str(k): float(v) for k, v in raw["recovery_tier_shares"].items()},
        hardware=dict(raw["hardware"]),
    )
