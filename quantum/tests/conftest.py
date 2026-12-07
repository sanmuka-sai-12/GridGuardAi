"""Shared session fixtures for Q12 Quantum tests reusing frozen v5.2/ML/DT layers."""

from __future__ import annotations

import pytest

from digital_twin.core.config_loader import load_dt_config
from digital_twin.network import load_simbench_network
from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios
from digital_twin.services import generate_ml_forecast_window
from quantum.core.config_loader import load_quantum_config


@pytest.fixture(scope="session")
def dt_cfg():
    return load_dt_config()


@pytest.fixture(scope="session")
def q_cfg():
    return load_quantum_config()


@pytest.fixture(scope="session")
def lv1_network(dt_cfg):
    net = load_simbench_network("LV1.101", asset_mode="simbench_lv1_hybrid_india_wind", cfg=dt_cfg)
    fc = generate_ml_forecast_window(net, horizon_hours=24, cfg=dt_cfg)
    return load_simbench_network(
        "LV1.101",
        asset_mode="simbench_lv1_hybrid_india_wind",
        soh_health_factor=fc.battery_soh_pct / 100.0,
        cfg=dt_cfg,
    )


@pytest.fixture(scope="session")
def lv1_forecast(lv1_network, dt_cfg):
    return generate_ml_forecast_window(lv1_network, horizon_hours=24, cfg=dt_cfg)


@pytest.fixture(scope="session")
def demand_spike_inputs(lv1_network, lv1_forecast, dt_cfg):
    sc = get_builtin_scenarios("LV1.101", dt_cfg)["demand_spike"]
    sn, sfc, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, sc)
    return sn, sfc, sc
