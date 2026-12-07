"""DT-9 Tests: ML forecast integration, units, SHA-256 verification, SOH vs SOC, and scenarios."""

from __future__ import annotations

import pytest

from digital_twin.core.exceptions import ForecastIntegrationError
from digital_twin.network import load_simbench_network
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.services import generate_ml_forecast_window


def test_ml_forecast_window_provenance_units_and_soh_separation(lv1_forecast, dt_cfg):
    assert lv1_forecast.horizon_hours == 24
    assert len(lv1_forecast.timestamps) == 24
    assert lv1_forecast.ml_provenance["sha256_verified"] is True
    assert 0.0 <= min(lv1_forecast.solar_kw) <= max(lv1_forecast.solar_kw) <= 500.0
    assert 20.0 <= lv1_forecast.battery_soh_pct <= 100.0
    # Midnight start guarantees some zero-solar nighttime hours cleanly
    assert min(lv1_forecast.solar_kw) == 0.0

    # Verify SOH scales capacity without replacing SOC initial state
    net_soh = load_simbench_network("LV1.101", asset_mode="simbench_lv1_native", soh_health_factor=0.80, cfg=dt_cfg)
    first_st = next(iter(net_soh.storage_units.values()))
    assert pytest.approx(first_st.effective_energy_kwh, abs=1e-4) == first_st.energy_capacity_kwh * 0.80
    assert first_st.soc_initial_ratio == 0.50


def test_invalid_forecast_horizon_or_task_raises(lv1_network, dt_cfg):
    with pytest.raises(ForecastIntegrationError):
        generate_ml_forecast_window(lv1_network, horizon_hours=500, cfg=dt_cfg)
    with pytest.raises(ForecastIntegrationError):
        generate_ml_forecast_window(lv1_network, demand_task="unknown_task", cfg=dt_cfg)


def test_all_required_disturbance_scenarios_preserve_source_immutability(lv1_network, lv1_forecast, dt_cfg):
    scenarios = get_builtin_scenarios("LV1.101", cfg=dt_cfg)
    required = {
        "baseline_normal",
        "solar_collapse",
        "wind_failure",
        "demand_spike",
        "line_outage",
        "battery_failure",
        "diesel_unavailable",
        "multi_disturbance",
    }
    assert required <= set(scenarios.keys())

    orig_peak_sol = max(lv1_forecast.solar_kw)
    orig_peak_dem = max(lv1_forecast.demand_kw)

    _, sc_sol, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, scenarios["solar_collapse"])
    assert max(sc_sol.solar_kw) < orig_peak_sol
    assert max(lv1_forecast.solar_kw) == orig_peak_sol  # Original unmutated!

    net_bat, _, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, scenarios["battery_failure"])
    assert len(net_bat.storage_units) == 0
    assert len(lv1_network.storage_units) == 5

    net_dies, _, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, scenarios["diesel_unavailable"])
    assert len(net_dies.diesel_units) == 0

    _, sc_dem, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, scenarios["demand_spike"])
    assert max(sc_dem.demand_kw) > orig_peak_dem

    net_line, _, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, scenarios["line_outage"])
    assert net_line.lines["LV1.101 Line 10"].in_service is False
    assert lv1_network.lines["LV1.101 Line 10"].in_service is True
