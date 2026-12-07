"""DT-9 Tests: SimBench network loading, asset modes, and topology islanding checks."""

from __future__ import annotations

import pytest

from digital_twin.core.exceptions import NetworkLoadError
from digital_twin.network import load_simbench_network
from digital_twin.topology import analyze_topology


def test_simbench_lv1_loads_exact_buses_lines_trafo_and_assets(lv1_network):
    assert lv1_network.subnet == "LV1.101"
    assert len(lv1_network.buses) == 15
    assert len(lv1_network.lines) == 13
    assert len(lv1_network.transformers) == 1
    assert len(lv1_network.loads) == 28
    assert len(lv1_network.storage_units) == 5
    assert len(lv1_network.diesel_units) == 1
    assert pytest.approx(sum(l.p_nominal_kw for l in lv1_network.loads.values()), abs=0.2) == 181.3
    assert pytest.approx(sum(s.energy_capacity_kwh for s in lv1_network.storage_units.values()), abs=0.5) == 412.0


def test_invalid_subnet_raises_network_load_error(dt_cfg):
    with pytest.raises(NetworkLoadError):
        load_simbench_network("NON_EXISTENT_SUBNET_999", cfg=dt_cfg)


def test_topology_radial_normal_and_line_outage_islanding(lv1_network):
    ok = analyze_topology(lv1_network)
    assert ok.is_fully_connected is True
    assert ok.is_radial_main_component is True
    assert ok.islanded_load_kw == 0.0

    out = analyze_topology(lv1_network, outage_lines=["LV1.101 Line 10"])
    assert out.is_fully_connected is False
    assert "LV1.101 Bus 1" in out.islanded_buses
    assert out.islanded_load_kw > 0.0
    assert "LV1.101 Line 10" in out.outaged_lines


def test_explicit_demo_ratings_never_contaminate_native_simbench(dt_cfg):
    native = load_simbench_network("LV1.101", asset_mode="simbench_lv1_native", cfg=dt_cfg)
    assert len(native.diesel_units) == 0
    assert pytest.approx(sum(r.p_rated_kw for r in native.res_units.values()), abs=0.5) == 468.2

    demo = load_simbench_network("LV1.101", asset_mode="indian_microgrid_95kw_demo", cfg=dt_cfg)
    assert pytest.approx(demo.res_units["DEMO_SOLAR_95KW"].p_rated_kw) == 95.0
    assert pytest.approx(demo.res_units["DEMO_WIND_85KW"].p_rated_kw) == 85.0
    assert pytest.approx(demo.storage_units["DEMO_BESS_240KWH"].energy_capacity_kwh) == 240.0
    assert pytest.approx(demo.diesel_units["DEMO_DIESEL_100KW"].rated_kw) == 100.0
