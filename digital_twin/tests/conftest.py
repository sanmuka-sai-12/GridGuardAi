"""Pytest fixtures for Digital Twin & MILP Optimization tests."""

from __future__ import annotations

import pytest

from digital_twin.core import load_dt_config
from digital_twin.network import load_simbench_network
from digital_twin.services import generate_ml_forecast_window


@pytest.fixture(scope="session")
def dt_cfg():
    return load_dt_config()


@pytest.fixture(scope="session")
def lv1_network(dt_cfg):
    return load_simbench_network("LV1.101", asset_mode="simbench_lv1_hybrid_india_wind", cfg=dt_cfg)


@pytest.fixture(scope="session")
def lv1_forecast(lv1_network, dt_cfg):
    return generate_ml_forecast_window(lv1_network, horizon_hours=24, demand_task="demand_nldc_hourly", cfg=dt_cfg)
