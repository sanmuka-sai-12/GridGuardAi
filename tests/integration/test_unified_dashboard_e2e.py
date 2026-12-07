"""UI-18 End-to-End Full-Stack API Integration Tests covering Workflows A-F, Auth/RBAC, Async Jobs & Exports."""

from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient

from backend.main import app
from backend.security.auth import ensure_user_exists

client = TestClient(app)


def _login_as(username: str, password: str, role: str) -> str:
    ensure_user_exists(username, password, role=role, overwrite_password=True)
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_rbac_auth_viewer_self_reg_and_permission_enforcement():
    # Self-registration of elevated role MUST fail 403; viewer succeeds 201
    u_name = f"viewer_{uuid.uuid4().hex[:6]}"
    r_esc = client.post("/api/auth/register", json={"username": u_name, "password": "pw_secure_123", "role": "administrator"})
    assert r_esc.status_code == 403

    r_ok = client.post("/api/auth/register", json={"username": u_name, "password": "pw_secure_123", "role": "viewer"})
    assert r_ok.status_code == 201

    v_tok = _login_as(u_name, "pw_secure_123", "viewer")
    # Viewer MUST be blocked from submitting optimization jobs or exporting reports (403) or admin users list (403)
    assert client.post("/api/jobs/milp", json={"scenario_id": "demand_spike"}, headers={"Authorization": f"Bearer {v_tok}"}).status_code == 403
    assert client.get("/api/reports/export?report_type=benchmark&export_format=csv", headers={"Authorization": f"Bearer {v_tok}"}).status_code == 403
    assert client.get("/api/auth/users", headers={"Authorization": f"Bearer {v_tok}"}).status_code == 403

    # Unauthenticated protected requests MUST return 401
    assert client.post("/api/jobs/milp", json={"scenario_id": "demand_spike"}).status_code == 401
    assert client.get("/api/auth/me").status_code == 401

    # Preferences write/read roundtrip
    assert client.put("/api/preferences", json={"theme": "light", "default_subnet": "LV1.101", "default_horizon_hours": 24}, headers={"Authorization": f"Bearer {v_tok}"}).status_code == 200
    assert client.get("/api/preferences", headers={"Authorization": f"Bearer {v_tok}"}).json()["theme"] == "light"


def test_workflow_a_ml_forecasting_anomaly_and_soh():
    r_mod = client.get("/api/ml/models")
    assert r_mod.status_code == 200 and r_mod.json()["count"] == 11

    r_fc = client.get("/api/ml/forecast/demand_nldc_hourly?horizon=24&offset=0")
    assert r_fc.status_code == 200
    body = r_fc.json()
    assert len(body["series"]) == 24
    assert body["units"] == "MW"

    # RESEARCH_ONLY model must stay blocked 403
    r_ro = client.get("/api/ml/forecast/diesel_and_simbench_research_only")
    assert r_ro.status_code == 403

    r_anom = client.get("/api/ml/anomaly?limit=40")
    assert r_anom.status_code == 200 and r_anom.json()["rows_evaluated"] == 40

    r_soh = client.get("/api/ml/soh?limit=10")
    assert r_soh.status_code == 200 and r_soh.json()["units"] == "percent"


def test_workflow_b_digital_twin_normal_vs_disturbed_simulation():
    r_sim = client.post("/api/digital-twin/simulate", json={"scenario_id": "demand_spike", "hour": 19})
    assert r_sim.status_code == 200
    data = r_sim.json()
    assert data["normal_state"]["converged"] is True
    assert data["disturbed_state"]["demand_kw"] > data["normal_state"]["demand_kw"]


def test_workflow_c_d_e_f_jobs_history_comparison_monitoring_and_exports():
    op_tok = _login_as(f"op_{uuid.uuid4().hex[:6]}", "op_pw_secure_123", "operator")
    headers = {"Authorization": f"Bearer {op_tok}"}

    # Workflow C: Async MILP job submission & polling
    r_mj = client.post("/api/jobs/milp", json={"scenario_id": "demand_spike", "mode": "emergency_resilience"}, headers=headers)
    assert r_mj.status_code == 202
    m_job_id = r_mj.json()["job_id"]
    m_done = None
    for _ in range(30):
        st = client.get(f"/api/jobs/{m_job_id}").json()
        if st["status"] in ("completed", "failed"):
            m_done = st
            break
        time.sleep(0.25)
    assert m_done is not None and m_done["status"] == "completed" and m_done["result_id"] is not None

    # Workflow D: Async QAOA job submission & polling
    r_qj = client.post(
        "/api/jobs/qaoa",
        json={"scenario_id": "demand_spike", "problem_id": "discrete_recovery_v1", "reps": 1, "shots": 512, "max_evals": 35, "seed": 42},
        headers=headers,
    )
    assert r_qj.status_code == 202
    q_job_id = r_qj.json()["job_id"]
    q_done = None
    for _ in range(40):
        st = client.get(f"/api/jobs/{q_job_id}").json()
        if st["status"] in ("completed", "failed"):
            q_done = st
            break
        time.sleep(0.25)
    assert q_done is not None and q_done["status"] == "completed" and q_done["result_id"] is not None

    # Workflow E: Resilience, Comparison & Experiment History
    assert client.get("/api/resilience/summary").status_code == 200
    assert client.get("/api/quantum/benchmarks").status_code == 200
    r_hist = client.get("/api/experiments?page=1&page_size=10&kind=all")
    assert r_hist.status_code == 200 and r_hist.json()["total"] >= 2
    assert client.get("/api/monitoring/health").status_code == 200

    # Workflow F: Exports in CSV, XLSX, and PDF
    for fmt, prefix in [("csv", b"# Project"), ("xlsx", b"PK"), ("pdf", b"%PDF")]:
        exp_resp = client.get(f"/api/reports/export?report_type=milp&export_format={fmt}&ref_id={m_done['result_id']}", headers=headers)
        assert exp_resp.status_code == 200
        assert exp_resp.content.startswith(prefix)
