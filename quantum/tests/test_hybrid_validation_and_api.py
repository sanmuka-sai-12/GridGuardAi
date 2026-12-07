"""Q12 Tests: Candidate decoding, AC PF feasibility gate, Hybrid fallbacks, Hardware guard, DB & FastAPI."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app
from quantum.core.exceptions import HardwareProviderUnavailableError
from quantum.decoders import decode_bitstring_to_decisions
from quantum.providers import IBMQuantumProviderAdapter, inspect_quantum_provider_status
from quantum.qubo import build_recovery_qubo
from quantum.services import run_hybrid_quantum_optimization
from quantum.validation import validate_quantum_candidate

client = TestClient(app)


def test_classical_validator_rejects_grid_overload_even_with_low_qubo_energy(lv1_network, lv1_forecast, dt_cfg, q_cfg):
    from digital_twin.scenarios import apply_scenario_to_inputs, get_builtin_scenarios

    sc = get_builtin_scenarios("LV1.101", dt_cfg)["multi_disturbance"]
    sn, sfc, _ = apply_scenario_to_inputs(lv1_network, lv1_forecast, sc)
    q = build_recovery_qubo(sn, sfc, sc, problem_id="discrete_recovery_v1", cfg=q_cfg)

    # Candidate '001110': diesel OFF (0), BESS OFF (0), full load ON (111) -> overloads 160 kVA trafo at ~119%
    cand_bad = decode_bitstring_to_decisions(q, "001110", sample_count=50, total_shots=100)
    assert cand_bad.is_qubo_constraint_valid is True
    val_bad = validate_quantum_candidate(sn, sfc, sc, q, cand_bad, cfg=dt_cfg)
    assert val_bad.grid_feasible is False
    assert val_bad.max_trafo_pct > 100.0
    assert val_bad.validation_status == "REJECTED_GRID_VIOLATION"

    # Candidate '101110': diesel ON (1) -> clears AC Newton-Raphson power flow cleanly!
    cand_good = decode_bitstring_to_decisions(q, "101110", sample_count=50, total_shots=100)
    val_good = validate_quantum_candidate(sn, sfc, sc, q, cand_good, cfg=dt_cfg)
    assert val_good.grid_feasible is True
    assert val_good.max_trafo_pct <= 100.0
    assert val_good.validation_status == "VALIDATED_FEASIBLE"


def test_hybrid_workflow_and_explicit_milp_fallback(q_cfg):
    # Happy path on demand_spike
    res_ok = run_hybrid_quantum_optimization(
        scenario_id="demand_spike",
        reps=1,
        shots=512,
        max_evals=40,
        seed=42,
        persist=False,
        q_cfg=q_cfg,
    )
    assert res_ok["source_selected"] == "qaoa_validated_feasible"
    assert res_ok["fallback_used"] is False
    assert res_ok["best_feasible_candidate"]["grid_feasible"] is True
    assert res_ok["milp_reference"]["grid_feasible"] is True

    # Forced QAOA failure MUST degrade cleanly to explicit classical_milp_fallback (never fake QAOA!)
    res_fb = run_hybrid_quantum_optimization(
        scenario_id="demand_spike",
        persist=False,
        simulate_qaoa_failure=True,
        q_cfg=q_cfg,
    )
    assert res_fb["fallback_used"] is True
    assert res_fb["source_selected"] == "classical_milp_fallback"
    assert "qaoa_execution_error" in (res_fb["fallback_reason"] or "")


def test_hardware_provider_abstraction_fails_closed_without_secrets():
    st = inspect_quantum_provider_status()
    assert st["fallback_mode"] == "local_qiskit_aer_simulator"
    adapter = IBMQuantumProviderAdapter()
    try:
        adapter.execute_on_hardware(None)  # type: ignore[arg-type]
        raised = False
    except HardwareProviderUnavailableError:
        raised = True
    assert raised is True


def test_quantum_fastapi_and_postgres_roundtrip():
    r_st = client.get("/api/quantum/status")
    assert r_st.status_code == 200
    assert "discrete_recovery_v1" in r_st.json()["supported_problems"]

    r_qubo = client.post("/api/quantum/qubo/generate", json={"scenario_id": "demand_spike", "problem_id": "discrete_recovery_v1"})
    assert r_qubo.status_code == 200
    assert r_qubo.json()["equivalence"]["equivalent"] is True

    r_run = client.post(
        "/api/quantum/qaoa/run",
        json={"scenario_id": "demand_spike", "problem_id": "discrete_recovery_v1", "reps": 1, "shots": 512, "max_evals": 35, "seed": 42},
    )
    assert r_run.status_code == 200
    exp_id = r_run.json()["experiment_id"]

    r_list = client.get("/api/quantum/runs")
    assert r_list.status_code == 200 and any(r["experiment_id"] == exp_id for r in r_list.json()["runs"])

    r_one = client.get(f"/api/quantum/runs/{exp_id}")
    assert r_one.status_code == 200 and r_one.json()["experiment_id"] == exp_id

    r_cand = client.get(f"/api/quantum/runs/{exp_id}/candidates")
    assert r_cand.status_code == 200 and len(r_cand.json()["candidates"]) >= 1

    r_val = client.get(f"/api/quantum/runs/{exp_id}/validation")
    assert r_val.status_code == 200 and r_val.json()["milp_reference"]["grid_feasible"] is True
