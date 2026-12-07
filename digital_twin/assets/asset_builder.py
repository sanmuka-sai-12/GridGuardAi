"""Validated equipment builders and asset-mode factory (DT-3)."""

from __future__ import annotations

import numpy as np

from digital_twin.core.config_loader import DTConfig
from digital_twin.core.models import DieselAsset, RESAsset, StorageAsset


def fit_cat_c71_fuel_linearization(cfg: DTConfig) -> tuple[float, float]:
    """Fit ``fuel_L_per_h = slope * P_kW + intercept`` strictly from CAT C7.1 test points."""
    diesel_ref = cfg.verified_equipment["diesel"]["backup_units"][0]
    rated_kw = float(diesel_ref["rated_kw"])
    pts = diesel_ref["fuel_curve_points"]
    p_vals = np.array([float(pt["load_percent"]) / 100.0 * rated_kw for pt in pts], dtype=float)
    f_vals = np.array([float(pt["fuel_l_per_hour"]) for pt in pts], dtype=float)
    slope, intercept = np.polyfit(p_vals, f_vals, 1)
    return round(float(slope), 6), round(float(max(intercept, 0.0)), 6)


def build_cat_c71_diesel_asset(cfg: DTConfig, bus_id: str, *, cap_ratio: float = 1.0) -> DieselAsset:
    """Create validated Caterpillar C7.1 (200 kW) backup unit using v5.2 datasheet fuel points."""
    d_cfg = cfg.verified_equipment["diesel"]
    unit = d_cfg["backup_units"][0]
    slope, intercept = fit_cat_c71_fuel_linearization(cfg)
    rated_kw = float(unit["rated_kw"]) * float(cap_ratio)
    min_kw = min(float(unit["min_load_kw"]), rated_kw)
    return DieselAsset(
        unit_id=str(unit["unit_id"]),
        bus_id=bus_id,
        rated_kw=rated_kw,
        min_load_kw=min_kw,
        ramp_rate_kw_per_h=float(cfg.assumptions["diesel_ramp_rate_kw_per_hour"]["value"]),
        min_up_hours=int(cfg.assumptions["diesel_min_up_hours"]["value"]),
        fuel_slope_l_per_kwh=slope,
        fuel_intercept_l_per_h=intercept * float(cap_ratio),
        fuel_cost_per_liter=float(d_cfg["fuel_cost_per_liter"]),
        startup_cost=float(d_cfg["startup_cost_currency"]),
        emission_factor_ton_mwh=float(unit["emission_factor_ton_mwh"]),
        provenance="diesel_equipment_v5.2:CAT_C7.1",
    )


def build_explicit_demo_assets(
    cfg: DTConfig,
    solar_bus: str,
    wind_bus: str,
    storage_bus: str,
    diesel_bus: str,
    *,
    soh_health_factor: float = 1.0,
) -> tuple[dict[str, RESAsset], dict[str, StorageAsset], dict[str, DieselAsset]]:
    """Build explicit Indian 95 kW PV / 85 kW Wind / 240 kWh BESS / 100 kW Diesel demo preset."""
    demo = cfg.assumptions["indian_microgrid_demo_ratings"]
    b_ref = cfg.verified_equipment["battery"]
    slope, intercept = fit_cat_c71_fuel_linearization(cfg)
    d_cfg = cfg.verified_equipment["diesel"]

    res = {
        "DEMO_SOLAR_95KW": RESAsset(
            res_id="DEMO_SOLAR_95KW",
            bus_id=solar_bus,
            res_type="solar",
            p_rated_kw=float(demo["solar_kw"]),
            profile_name="ML_SOLAR_NORMALIZED",
            provenance="explicit_demo_preset",
        ),
        "DEMO_WIND_85KW": RESAsset(
            res_id="DEMO_WIND_85KW",
            bus_id=wind_bus,
            res_type="wind",
            p_rated_kw=float(demo["wind_kw"]),
            profile_name="ML_WIND_NORMALIZED",
            provenance="explicit_demo_preset",
        ),
    }
    stor = {
        "DEMO_BESS_240KWH": StorageAsset(
            storage_id="DEMO_BESS_240KWH",
            bus_id=storage_bus,
            energy_capacity_kwh=float(demo["battery_kwh"]),
            max_charge_kw=120.0,
            max_discharge_kw=120.0,
            charge_efficiency=float(b_ref["reference_bess_unit"]["charge_efficiency"]),
            discharge_efficiency=float(b_ref["reference_bess_unit"]["discharge_efficiency"]),
            soc_min_ratio=float(b_ref["min_soc_ratio"]),
            soc_max_ratio=float(b_ref["max_soc_ratio"]),
            soc_initial_ratio=0.50,
            soh_health_factor=float(soh_health_factor),
            provenance="explicit_demo_preset_with_v5.2_eff",
        )
    }
    diesel = {
        "DEMO_DIESEL_100KW": DieselAsset(
            unit_id="DEMO_DIESEL_100KW",
            bus_id=diesel_bus,
            rated_kw=float(demo["diesel_kw"]),
            min_load_kw=20.0,
            ramp_rate_kw_per_h=100.0,
            min_up_hours=1,
            fuel_slope_l_per_kwh=slope,
            fuel_intercept_l_per_h=intercept * 0.5,
            fuel_cost_per_liter=float(d_cfg["fuel_cost_per_liter"]),
            startup_cost=float(d_cfg["startup_cost_currency"]),
            emission_factor_ton_mwh=0.68,
            provenance="explicit_demo_preset_with_cat_curve",
        )
    }
    return res, stor, diesel
