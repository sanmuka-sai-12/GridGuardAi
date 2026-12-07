import pytest
from fastapi import HTTPException

from backend.main import app, health_check
from backend.routers.auth import RegisterRequest, api_register
from backend.security import auth


def test_bootstrap_names_and_current_permissions(monkeypatch):
    monkeypatch.setattr(auth, "is_postgres_available", lambda: False)
    monkeypatch.setattr(auth, "_MEM_USERS", {})
    monkeypatch.setenv("GRIDGUARD_ENV", "development")
    monkeypatch.setenv("GRIDGUARD_ADMIN_PASSWORD", "bootstrap-password")

    with pytest.raises(HTTPException) as denied:
        api_register(RegisterRequest(username=" Admin ", password="registration-password"))
    assert denied.value.status_code == 409

    admin = auth.authenticate_user("admin", "bootstrap-password")
    assert admin is not None
    token = auth.create_access_token(admin)
    require_admin = auth.require_role("administrator")
    assert require_admin(auth.decode_access_token(token)).role == "administrator"

    auth.update_user_role("admin", "viewer")
    with pytest.raises(HTTPException) as demoted:
        require_admin(auth.decode_access_token(token))
    assert demoted.value.status_code == 403
    assert auth.authenticate_user("admin", "bootstrap-password").role == "viewer"


def test_production_protects_direct_simulation_writes(monkeypatch):
    monkeypatch.setenv("GRIDGUARD_ENV", "production")
    monkeypatch.setenv("GRIDGUARD_REQUIRE_AUTH", "false")
    paths = app.openapi()["paths"]

    for route in ("/api/scenarios", "/api/optimization/run", "/api/quantum/qaoa/run"):
        assert {"HTTPBearer": []} in paths[route]["post"]["security"]
    assert {"HTTPBearer": []} in paths["/api/jobs"]["get"]["security"]

    with pytest.raises(HTTPException) as denied:
        auth.require_simulation_role("administrator", "operator")(None)
    assert denied.value.status_code == 401


def test_classical_health_endpoint_imports_without_aer():
    response = health_check()
    with pytest.raises(StopIteration) as result:
        response.send(None)
    assert result.value.value == {"status": "ok"}
