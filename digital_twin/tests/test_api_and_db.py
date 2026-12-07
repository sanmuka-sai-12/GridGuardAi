"""DT-9 Tests: FastAPI endpoints & PostgreSQL persistence integration."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_digital_twin_api_network_and_status_endpoints():
    r_health = client.get("/api/health")
    assert r_health.status_code == 200 and r_health.json()["status"] == "ok"

    r_status = client.get("/api/digital-twin/status")
    assert r_status.status_code == 200
    st = r_status.json()
    assert st["highs_milp_available"] is True
    assert st["ml_models_registered"] == 11

    r_net = client.get("/api/digital-twin/network", params={"subnet": "LV1.101"})
    assert r_net.status_code == 200
    body = r_net.json()
    assert body["network_summary"]["bus_count"] == 15
    assert "decision_support_notice" in body


def test_scenarios_and_optimization_run_persistence_roundtrip():
    r_list = client.get("/api/scenarios")
    assert r_list.status_code == 200
    assert len(r_list.json()["scenarios"]) >= 8

    custom = {
        "scenario_id": "dt9_api_test_scenario",
        "scenario_type": "api_integration_probe",
        "description": "DT-9 automated API scenario test",
        "subnet": "LV1.101",
        "demand_multiplier": 1.10,
        "solar_multiplier": 0.90,
        "wind_multiplier": 1.0,
        "battery_available": True,
        "diesel_cap_ratio": 1.0,
    }
    r_create = client.post("/api/scenarios", json=custom)
    assert r_create.status_code == 201

    r_opt = client.post(
        "/api/optimization/run",
        json={"scenario_id": "dt9_api_test_scenario", "mode": "baseline_economic"},
    )
    assert r_opt.status_code == 200
    run_data = r_opt.json()
    run_id = run_data["run_id"]
    assert run_data["is_optimal"] is True
    assert run_data["grid_feasible"] is True

    r_get = client.get(f"/api/optimization/{run_id}")
    assert r_get.status_code == 200
    assert r_get.json()["run_id"] == run_id

    r_val = client.get(f"/api/optimization/{run_id}/validation")
    assert r_val.status_code == 200
    assert r_val.json()["validation"]["grid_feasible"] is True
