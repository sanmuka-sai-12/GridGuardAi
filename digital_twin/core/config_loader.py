"""Configuration & validated v5.2 reference parameter loader for Digital Twin."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class DTConfig:
    project_root: Path
    dataset_version: str
    simbench_dir: Path
    optimization_input_dir: Path
    default_subnet: str
    default_asset_mode: str
    voltage_min_pu: float
    voltage_max_pu: float
    max_branch_loading_pct: float
    nominal_frequency_hz: float
    default_horizon_hours: int
    dt_step_hours: float
    random_seed: int
    solver_name: str
    solver_time_limit_seconds: float
    solver_mip_rel_gap: float
    assumptions: dict[str, Any]
    verified_equipment: dict[str, Any]


def load_dt_config(project_root: Path | None = None) -> DTConfig:
    """Load DT configuration and validated optimization assumptions/equipment references."""
    root = project_root or Path(__file__).resolve().parents[2]
    cfg_raw = yaml.safe_load((root / "digital_twin" / "config" / "dt_config.yaml").read_text(encoding="utf-8"))
    assump_raw = yaml.safe_load(
        (root / "digital_twin" / "config" / "optimization_assumptions.yaml").read_text(encoding="utf-8")
    )

    opt_dir = root / cfg_raw["optimization_input_dir"]
    diesel_ref = json.loads((opt_dir / "diesel.json").read_text(encoding="utf-8"))
    battery_ref = json.loads((opt_dir / "battery.json").read_text(encoding="utf-8"))
    limits_ref = json.loads((opt_dir / "grid_constraints.json").read_text(encoding="utf-8"))

    return DTConfig(
        project_root=root,
        dataset_version=str(cfg_raw["dataset_version"]),
        simbench_dir=root / cfg_raw["simbench_dir"],
        optimization_input_dir=opt_dir,
        default_subnet=str(cfg_raw["default_subnet"]),
        default_asset_mode=str(cfg_raw["default_asset_mode"]),
        voltage_min_pu=float(cfg_raw["voltage_min_pu"]),
        voltage_max_pu=float(cfg_raw["voltage_max_pu"]),
        max_branch_loading_pct=float(cfg_raw["max_branch_loading_pct"]),
        nominal_frequency_hz=float(cfg_raw["nominal_frequency_hz"]),
        default_horizon_hours=int(cfg_raw["default_horizon_hours"]),
        dt_step_hours=float(cfg_raw["dt_step_hours"]),
        random_seed=int(cfg_raw["random_seed"]),
        solver_name=str(cfg_raw["solver_name"]),
        solver_time_limit_seconds=float(cfg_raw["solver_time_limit_seconds"]),
        solver_mip_rel_gap=float(cfg_raw["solver_mip_rel_gap"]),
        assumptions=assump_raw["configurable_assumptions"],
        verified_equipment={
            "diesel": diesel_ref,
            "battery": battery_ref,
            "limits": limits_ref,
        },
    )
