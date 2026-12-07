"""Core dataclasses for GridGuardAI Digital Twin, assets, forecasts, scenarios, and optimization."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class BusSpec:
    bus_id: str
    voltage_kv: float
    vm_min_pu: float
    vm_max_pu: float
    is_slack: bool = False
    subnet: str = ""
    raw_node_ids: tuple[str, ...] = ()
    x_coord: float | None = None
    y_coord: float | None = None


@dataclass(frozen=True)
class LineSpec:
    line_id: str
    from_bus: str
    to_bus: str
    line_type: str
    length_km: float
    r_ohm_per_km: float
    x_ohm_per_km: float
    b_us_per_km: float
    i_max_ka: float
    loading_max_pct: float = 100.0
    in_service: bool = True


@dataclass(frozen=True)
class TransformerSpec:
    trafo_id: str
    hv_bus: str
    lv_bus: str
    s_mva: float
    vm_hv_kv: float
    vm_lv_kv: float
    vm_imp_pct: float
    p_cu_kw: float
    p_fe_kw: float = 0.0
    tap_pos: float = 0.0
    d_vm_pct: float = 2.5
    loading_max_pct: float = 100.0
    in_service: bool = True


@dataclass(frozen=True)
class LoadAsset:
    load_id: str
    bus_id: str
    p_nominal_kw: float
    q_nominal_kvar: float
    profile_name: str
    critical_share: float = 0.45
    provenance: str = "simbench_v5.2"


@dataclass(frozen=True)
class RESAsset:
    res_id: str
    bus_id: str
    res_type: str  # 'solar' or 'wind'
    p_rated_kw: float
    profile_name: str
    provenance: str = "simbench_v5.2"


@dataclass(frozen=True)
class StorageAsset:
    storage_id: str
    bus_id: str
    energy_capacity_kwh: float
    max_charge_kw: float
    max_discharge_kw: float
    charge_efficiency: float
    discharge_efficiency: float
    soc_min_ratio: float
    soc_max_ratio: float
    soc_initial_ratio: float
    soh_health_factor: float = 1.0  # Explicitly distinct from operational SOC!
    provenance: str = "simbench_v5.2"

    @property
    def effective_energy_kwh(self) -> float:
        return self.energy_capacity_kwh * self.soh_health_factor


@dataclass(frozen=True)
class DieselAsset:
    unit_id: str
    bus_id: str
    rated_kw: float
    min_load_kw: float
    ramp_rate_kw_per_h: float
    min_up_hours: int
    fuel_slope_l_per_kwh: float
    fuel_intercept_l_per_h: float
    fuel_cost_per_liter: float
    startup_cost: float
    emission_factor_ton_mwh: float
    provenance: str = "diesel_equipment_v5.2"


@dataclass
class NetworkModel:
    subnet: str
    asset_mode: str
    slack_bus_id: str
    buses: dict[str, BusSpec]
    lines: dict[str, LineSpec]
    transformers: dict[str, TransformerSpec]
    loads: dict[str, LoadAsset]
    res_units: dict[str, RESAsset]
    storage_units: dict[str, StorageAsset]
    diesel_units: dict[str, DieselAsset]
    raw_switches_count: int
    raw_nodes_count: int
    grid_import_limit_kw: float
    grid_export_limit_kw: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "subnet": self.subnet,
            "asset_mode": self.asset_mode,
            "slack_bus_id": self.slack_bus_id,
            "bus_count": len(self.buses),
            "line_count": len(self.lines),
            "transformer_count": len(self.transformers),
            "load_count": len(self.loads),
            "res_count": len(self.res_units),
            "storage_count": len(self.storage_units),
            "diesel_count": len(self.diesel_units),
            "total_nominal_load_kw": round(sum(l.p_nominal_kw for l in self.loads.values()), 3),
            "total_installed_solar_kw": round(
                sum(r.p_rated_kw for r in self.res_units.values() if r.res_type == "solar"), 3
            ),
            "total_installed_wind_kw": round(
                sum(r.p_rated_kw for r in self.res_units.values() if r.res_type == "wind"), 3
            ),
            "total_storage_nominal_kwh": round(sum(s.energy_capacity_kwh for s in self.storage_units.values()), 3),
            "total_storage_effective_kwh": round(sum(s.effective_energy_kwh for s in self.storage_units.values()), 3),
            "total_storage_power_kw": round(sum(s.max_discharge_kw for s in self.storage_units.values()), 3),
            "total_diesel_kw": round(sum(d.rated_kw for d in self.diesel_units.values()), 3),
            "grid_import_limit_kw": round(self.grid_import_limit_kw, 3),
            "grid_export_limit_kw": round(self.grid_export_limit_kw, 3),
            "metadata": self.metadata,
        }


@dataclass
class ForecastWindow:
    horizon_hours: int
    timestamps: list[str]
    demand_kw: list[float]
    demand_p10_kw: list[float]
    demand_p90_kw: list[float]
    solar_kw: list[float]
    solar_p10_kw: list[float]
    solar_p90_kw: list[float]
    wind_kw: list[float]
    wind_p10_kw: list[float]
    wind_p90_kw: list[float]
    battery_soh_pct: float
    grid_price_import_per_kwh: list[float]
    grid_price_export_per_kwh: list[float]
    ml_provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScenarioDefinition:
    scenario_id: str
    scenario_type: str
    description: str
    subnet: str = "LV1.101"
    demand_multiplier: float = 1.0
    solar_multiplier: float = 1.0
    wind_multiplier: float = 1.0
    battery_available: bool = True
    diesel_cap_ratio: float = 1.0
    grid_available: bool = True
    outage_lines: list[str] = field(default_factory=list)
    disturbance_start_hour: int = 0
    disturbance_end_hour: int = 24
    initial_soc_ratio: float | None = None
    critical_load_share: float = 0.45
    random_seed: int = 42
    assumptions: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
