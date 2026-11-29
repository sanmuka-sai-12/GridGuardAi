"""Pydantic validation contracts for GridGuard simulation scenarios and optimization inputs."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ScenarioParametersContract(BaseModel):
    """Physical and operational parameters for a resilience scenario."""

    model_config = ConfigDict(extra="allow")

    demand_multiplier: float = Field(ge=0.0, le=10.0)
    solar_multiplier: float = Field(ge=0.0, le=10.0)
    wind_multiplier: float = Field(ge=0.0, le=10.0)
    battery_available: bool
    diesel_cap_ratio: float = Field(ge=0.0, le=1.0)
    outage_lines: list[str] = Field(default_factory=list)
    timestep_minutes: int = Field(default=60, ge=1, le=1440)


class ScenarioRecordContract(BaseModel):
    """Single resilience scenario entry."""

    model_config = ConfigDict(extra="allow")

    scenario_id: str = Field(min_length=1)
    scenario_type: str = Field(min_length=1)
    network_name: str = Field(min_length=1)
    parameters: ScenarioParametersContract
    created_at: str = Field(min_length=1)


class ScenarioBundleContract(BaseModel):
    """Top-level ``scenario.json`` contract."""

    model_config = ConfigDict(extra="allow")

    default_scenario_id: str = Field(min_length=1)
    scenarios: list[ScenarioRecordContract] = Field(min_length=1)
    schema_version: str = Field(default="1.0.0")
    dataset_version: str = Field(default="v1")
    pipeline_run_id: str | int | None = None

    @model_validator(mode="after")
    def _check_default_present(self) -> "ScenarioBundleContract":
        ids = {s.scenario_id for s in self.scenarios}
        if self.default_scenario_id not in ids:
            raise ValueError(f"default_scenario_id {self.default_scenario_id!r} not found in scenarios")
        return self


class BatteryOptimizationContract(BaseModel):
    """Physical bounds for ``reference_bess_unit`` in ``battery.json``."""

    model_config = ConfigDict(extra="allow")

    origin: str = Field(min_length=1)
    ess_max_kwh: float = Field(gt=0.0)
    max_charge_kw: float = Field(ge=0.0)
    max_discharge_kw: float = Field(ge=0.0)
    charge_efficiency: float = Field(gt=0.0, le=1.0)
    discharge_efficiency: float = Field(gt=0.0, le=1.0)
    roundtrip_efficiency: float = Field(gt=0.0, le=1.0)
    soc_min_pct: float = Field(ge=0.0, le=100.0)
    soc_max_pct: float = Field(ge=0.0, le=100.0)
    soc_initial_pct: float = Field(ge=0.0, le=100.0)

    @model_validator(mode="after")
    def _check_soc_bounds(self) -> "BatteryOptimizationContract":
        if not (self.soc_min_pct <= self.soc_initial_pct <= self.soc_max_pct):
            raise ValueError(
                f"Invalid SOC ordering: min={self.soc_min_pct}, initial={self.soc_initial_pct}, max={self.soc_max_pct}"
            )
        return self


def validate_scenario_bundle(payload: dict[str, Any]) -> ScenarioBundleContract:
    """Validate ``scenario.json`` payload against ``ScenarioBundleContract``."""
    return ScenarioBundleContract.model_validate(payload)


def validate_battery_optimization(payload: dict[str, Any]) -> BatteryOptimizationContract:
    """Validate ``battery.json`` ``reference_bess_unit`` payload."""
    unit = payload.get("reference_bess_unit", payload)
    return BatteryOptimizationContract.model_validate(unit)
