"""Authentication, RBAC management, and user preferences FastAPI router (UI-15)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Integer, JSON, String
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from backend.security.auth import (
    ROLE_PERMISSIONS,
    VALID_ROLES,
    UserContext,
    authenticate_user,
    create_access_token,
    ensure_user_exists,
    get_current_user_required,
    get_user_record,
    list_all_users,
    record_audit_log,
    require_rate_limit,
    require_role,
    update_user_role,
)
from data_platform.db.models import Base
from data_platform.db.session import get_session_factory, is_postgres_available

router = APIRouter(tags=["auth-and-preferences"])


class DashboardPreferenceDB(Base):
    __tablename__ = "dashboard_preferences"
    __table_args__ = {"schema": "gridguard"}

    username: Mapped[str] = mapped_column(String(64), primary_key=True)
    theme: Mapped[str] = mapped_column(String(16), nullable=False, default="dark")
    default_subnet: Mapped[str] = mapped_column(String(32), nullable=False, default="LV1.101")
    default_horizon_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    prefs_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


_MEM_PREFS: dict[str, dict[str, Any]] = {}


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    display_name: str = Field(default="", max_length=128)
    role: str = Field(default="viewer")


class RoleUpdateRequest(BaseModel):
    role: str = Field(..., min_length=3, max_length=32)


class PreferencesUpdateRequest(BaseModel):
    theme: str = Field(default="dark", pattern="^(dark|light)$")
    default_subnet: str = Field(default="LV1.101", max_length=32)
    default_horizon_hours: int = Field(default=24, ge=1, le=168)
    prefs_json: dict[str, Any] = Field(default_factory=dict)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@router.post("/api/auth/login", dependencies=[Depends(require_rate_limit("auth_login", max_requests=30, window_seconds=60))])
def api_login(req: LoginRequest) -> dict[str, Any]:
    user = authenticate_user(req.username, req.password)
    if user is None:
        record_audit_log(req.username, "anonymous", "login_failed", "/api/auth/login", 401)
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token = create_access_token(user)
    record_audit_log(user.username, user.role, "login_success", "/api/auth/login", 200)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "user_id": user.user_id,
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "permissions": sorted(user.permissions),
        },
    }


@router.post("/api/auth/register", status_code=201, dependencies=[Depends(require_rate_limit("auth_register", max_requests=20, window_seconds=60))])
def api_register(
    req: RegisterRequest,
    current: UserContext | None = Depends(lambda creds=None: None),
) -> dict[str, Any]:
    """Self-registration strictly creates 'viewer' accounts; elevated roles require Admin CLI or PATCH /users/{u}/role."""
    uname = req.username.strip().lower()
    if get_user_record(uname) is not None:
        raise HTTPException(status_code=409, detail=f"Username {uname!r} already exists.")
    assigned_role = "viewer"
    if req.role != "viewer":
        # Deny self-privilege escalation unconditionally
        raise HTTPException(status_code=403, detail="Self-registration only permits 'viewer' role; Administrator approval required for elevated roles.")
    created = ensure_user_exists(uname, req.password, role=assigned_role, display_name=req.display_name or uname.title())
    record_audit_log(uname, assigned_role, "register", "/api/auth/register", 201)
    return {"status": "created", "user": created}


@router.post("/api/auth/logout")
def api_logout(user: UserContext = Depends(get_current_user_required)) -> dict[str, str]:
    record_audit_log(user.username, user.role, "logout", "/api/auth/logout", 200)
    return {"status": "logged_out", "username": user.username}


@router.get("/api/auth/me")
def api_me(user: UserContext = Depends(get_current_user_required)) -> dict[str, Any]:
    return {
        "user_id": user.user_id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "permissions": sorted(user.permissions),
    }


@router.get("/api/auth/capabilities")
def api_auth_capabilities() -> dict[str, Any]:
    """Public auth metadata describing supported roles and whether env bootstrap accounts are active (zero secrets!)."""
    return {
        "roles": {k: sorted(v) for k, v in ROLE_PERMISSIONS.items()},
        "strict_auth_mode": os.getenv("GRIDGUARD_REQUIRE_AUTH", "false").strip().lower() in ("1", "true", "yes"),
        "self_registration_role": "viewer",
    }


@router.get("/api/auth/users")
def api_list_users(_admin: UserContext = Depends(require_role("administrator"))) -> dict[str, Any]:
    return {"users": list_all_users()}


@router.patch("/api/auth/users/{username}/role")
def api_update_role(
    username: str,
    req: RoleUpdateRequest,
    admin: UserContext = Depends(require_role("administrator")),
) -> dict[str, Any]:
    if req.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role {req.role!r}; expected {VALID_ROLES}.")
    updated = update_user_role(username, req.role)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"User {username!r} not found.")
    record_audit_log(admin.username, admin.role, "role_updated", f"/api/auth/users/{username}/role", 200, {"new_role": req.role})
    return {"status": "updated", "user": updated}


@router.get("/api/preferences")
def api_get_preferences(user: UserContext = Depends(get_current_user_required)) -> dict[str, Any]:
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                p = sess.get(DashboardPreferenceDB, user.username)
                if p is not None:
                    return {
                        "username": p.username,
                        "theme": p.theme,
                        "default_subnet": p.default_subnet,
                        "default_horizon_hours": p.default_horizon_hours,
                        "prefs_json": p.prefs_json,
                        "updated_at": p.updated_at,
                    }
        except SQLAlchemyError:
            pass
    return _MEM_PREFS.get(
        user.username,
        {
            "username": user.username,
            "theme": "dark",
            "default_subnet": "LV1.101",
            "default_horizon_hours": 24,
            "prefs_json": {},
            "updated_at": _utc_now(),
        },
    )


@router.put("/api/preferences")
def api_update_preferences(
    req: PreferencesUpdateRequest,
    user: UserContext = Depends(get_current_user_required),
) -> dict[str, Any]:
    payload = {
        "username": user.username,
        "theme": req.theme,
        "default_subnet": req.default_subnet,
        "default_horizon_hours": req.default_horizon_hours,
        "prefs_json": req.prefs_json,
        "updated_at": _utc_now(),
    }
    _MEM_PREFS[user.username] = payload
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                sess.merge(DashboardPreferenceDB(**payload))
                sess.commit()
        except SQLAlchemyError:
            pass
    return payload
