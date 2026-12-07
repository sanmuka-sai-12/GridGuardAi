"""JWT authentication, PBKDF2 password hashing, RBAC, audit logging, and sliding rate limits (UI-15)."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Boolean, Integer, JSON, String, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from data_platform.db.models import Base
from data_platform.db.session import get_session_factory, is_postgres_available

BOOTSTRAP_USERNAMES = frozenset({"admin", "operator", "analyst", "viewer"})

VALID_ROLES: tuple[str, ...] = ("administrator", "operator", "analyst", "viewer")

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "administrator": {"view", "analyze", "export", "run_scenarios", "run_optimization", "manage_users", "configure"},
    "operator": {"view", "analyze", "export", "run_scenarios", "run_optimization"},
    "analyst": {"view", "analyze", "export"},
    "viewer": {"view"},
}

# Ephemeral cryptographic secret generated at process startup if GRIDGUARD_AUTH_SECRET env var is unset (zero hardcoded secrets!)
_EPHEMERAL_SECRET = secrets.token_urlsafe(48)
_BEARER = HTTPBearer(auto_error=False)
_RATE_BUCKETS: dict[str, list[float]] = defaultdict(list)


class UserDB(Base):
    __tablename__ = "users"
    __table_args__ = {"schema": "gridguard"}

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AuditLogDB(Base):
    __tablename__ = "audit_logs"
    __table_args__ = {"schema": "gridguard"}

    audit_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    resource: Mapped[str] = mapped_column(String(128), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


# In-memory fallback stores used when PostgreSQL is unavailable in isolated unit tests
_MEM_USERS: dict[str, dict[str, Any]] = {}
_MEM_AUDITS: list[dict[str, Any]] = []


@dataclass(frozen=True)
class UserContext:
    user_id: str
    username: str
    display_name: str
    role: str
    permissions: set[str]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_production() -> bool:
    return os.getenv("GRIDGUARD_ENV", "").strip().lower() == "production"


def strict_auth_enabled() -> bool:
    return is_production() or os.getenv("GRIDGUARD_REQUIRE_AUTH", "").strip().lower() in {"1", "true", "yes"}


def _auth_secret() -> str:
    secret = os.getenv("GRIDGUARD_AUTH_SECRET", "").strip()
    if secret.startswith("replace_with_"):
        secret = ""
    if is_production() and len(secret.encode("utf-8")) < 32:
        raise HTTPException(status_code=503, detail="Authentication is not configured.")
    return secret or _EPHEMERAL_SECRET


def hash_password(password: str) -> str:
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 120_000).hex()
    return f"pbkdf2_sha256${salt}${dk}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        alg, salt, expected = stored_hash.split("$", 2)
        if alg != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 120_000).hex()
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def ensure_user_exists(
    username: str,
    password: str,
    *,
    role: str = "viewer",
    display_name: str | None = None,
    overwrite_password: bool = False,
    create_only: bool = False,
) -> dict[str, Any]:
    """Create or upsert user cleanly in PostgreSQL ``gridguard.users`` (PBKDF2 hashed, never plaintext)."""
    uname = username.strip().lower()
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role {role!r}; expected one of {VALID_ROLES}.")
    pw_hash = hash_password(password)
    row = {
        "user_id": f"usr-{uuid.uuid4().hex[:10]}",
        "username": uname,
        "display_name": display_name or uname.title(),
        "role": role,
        "password_hash": pw_hash,
        "is_active": True,
        "created_at": _utc_now(),
    }

    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                existing = sess.execute(select(UserDB).where(UserDB.username == uname)).scalar_one_or_none()
                if existing is not None:
                    if create_only:
                        raise HTTPException(status_code=409, detail="Username already exists.")
                    if overwrite_password:
                        existing.password_hash = pw_hash
                        existing.role = role
                        existing.display_name = display_name or existing.display_name
                    sess.commit()
                    row = {
                        "user_id": existing.user_id,
                        "username": existing.username,
                        "display_name": existing.display_name,
                        "role": existing.role,
                        "is_active": existing.is_active,
                        "created_at": existing.created_at,
                    }
                    return row
                sess.add(UserDB(**row))
                sess.commit()
                return {k: v for k, v in row.items() if k != "password_hash"}
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Username already exists.") from exc
        except SQLAlchemyError:
            pass

    if is_production():
        raise HTTPException(status_code=503, detail="Account storage is unavailable.")
    if create_only:
        if _MEM_USERS.setdefault(uname, row) is not row:
            raise HTTPException(status_code=409, detail="Username already exists.")
        return {k: v for k, v in row.items() if k != "password_hash"}
    if uname in _MEM_USERS and not overwrite_password:
        existing_mem = _MEM_USERS[uname]
        return {k: v for k, v in existing_mem.items() if k != "password_hash"}
    _MEM_USERS[uname] = row
    return {k: v for k, v in row.items() if k != "password_hash"}


def bootstrap_env_users() -> None:
    """Seed environment-configured bootstrap accounts ONLY when corresponding env vars are explicitly set."""
    mapping = [
        ("admin", "administrator", "GRIDGUARD_ADMIN_PASSWORD", "GridGuard Administrator"),
        ("operator", "operator", "GRIDGUARD_OPERATOR_PASSWORD", "Microgrid Operator"),
        ("analyst", "analyst", "GRIDGUARD_ANALYST_PASSWORD", "Energy Analyst"),
        ("viewer", "viewer", "GRIDGUARD_VIEWER_PASSWORD", "Dashboard Viewer"),
    ]
    for uname, role, env_key, label in mapping:
        pw = (os.getenv(env_key) or "").strip()
        if pw and len(pw) >= 6 and not pw.startswith("replace_with_") and get_user_record(uname) is None:
            try:
                ensure_user_exists(uname, pw, role=role, display_name=label, create_only=True)
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise


def get_user_record(username: str) -> dict[str, Any] | None:
    uname = username.strip().lower()
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                u = sess.execute(select(UserDB).where(UserDB.username == uname)).scalar_one_or_none()
                if u is not None:
                    return {
                        "user_id": u.user_id,
                        "username": u.username,
                        "display_name": u.display_name,
                        "role": u.role,
                        "password_hash": u.password_hash,
                        "is_active": u.is_active,
                        "created_at": u.created_at,
                    }
                return None
        except SQLAlchemyError:
            pass
    if is_production():
        raise HTTPException(status_code=503, detail="Account storage is unavailable.")
    return _MEM_USERS.get(uname)


def list_all_users() -> list[dict[str, Any]]:
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                rows = sess.execute(select(UserDB).order_by(UserDB.username)).scalars().all()
                return [
                    {
                        "user_id": r.user_id,
                        "username": r.username,
                        "display_name": r.display_name,
                        "role": r.role,
                        "is_active": r.is_active,
                        "created_at": r.created_at,
                    }
                    for r in rows
                ]
        except SQLAlchemyError:
            pass
    if is_production():
        raise HTTPException(status_code=503, detail="Account storage is unavailable.")
    return [{k: v for k, v in u.items() if k != "password_hash"} for u in _MEM_USERS.values()]


def update_user_role(username: str, new_role: str) -> dict[str, Any] | None:
    if new_role not in VALID_ROLES:
        raise ValueError(f"Invalid role {new_role!r}.")
    uname = username.strip().lower()
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                u = sess.execute(select(UserDB).where(UserDB.username == uname)).scalar_one_or_none()
                if u is not None:
                    u.role = new_role
                    sess.commit()
                    if uname in _MEM_USERS:
                        _MEM_USERS[uname]["role"] = new_role
                    return {
                        "user_id": u.user_id,
                        "username": u.username,
                        "display_name": u.display_name,
                        "role": u.role,
                        "is_active": u.is_active,
                    }
                return None
        except SQLAlchemyError:
            pass
    if is_production():
        raise HTTPException(status_code=503, detail="Account storage is unavailable.")
    if uname in _MEM_USERS:
        _MEM_USERS[uname]["role"] = new_role
        return {k: v for k, v in _MEM_USERS[uname].items() if k != "password_hash"}
    return None


def authenticate_user(username: str, password: str) -> UserContext | None:
    bootstrap_env_users()
    rec = get_user_record(username)
    if rec is None or not rec.get("is_active", True):
        return None
    if not verify_password(password, str(rec["password_hash"])):
        return None
    role = str(rec["role"])
    return UserContext(
        user_id=str(rec["user_id"]),
        username=str(rec["username"]),
        display_name=str(rec["display_name"]),
        role=role,
        permissions=ROLE_PERMISSIONS.get(role, {"view"}),
    )


def create_access_token(user: UserContext, *, expires_hours: int = 8) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.username,
        "uid": user.user_id,
        "name": user.display_name,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=expires_hours)).timestamp()),
    }
    return jwt.encode(payload, _auth_secret(), algorithm="HS256")


def decode_access_token(token: str) -> UserContext:
    secret = _auth_secret()
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"], options={"require": ["sub", "uid", "exp"]})
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired authentication token.") from exc

    record = get_user_record(payload["sub"])
    if not record or not record["is_active"] or record["user_id"] != payload["uid"]:
        raise HTTPException(status_code=401, detail="Account is unavailable.")
    role = record["role"]
    return UserContext(record["user_id"], record["username"], record["display_name"], role, ROLE_PERMISSIONS.get(role, {"view"}))


def get_current_user_optional(
    creds: HTTPAuthorizationCredentials | None = Depends(_BEARER),
) -> UserContext | None:
    if creds is None:
        return None
    return decode_access_token(creds.credentials)


def get_current_user_required(
    creds: HTTPAuthorizationCredentials | None = Depends(_BEARER),
) -> UserContext:
    if creds is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return decode_access_token(creds.credentials)


def require_role(*allowed_roles: str):
    def _dep(user: UserContext = Depends(get_current_user_required)) -> UserContext:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Role {user.role!r} lacks permission; required one of {list(allowed_roles)}.",
            )
        return user

    return _dep


def require_simulation_role(*allowed_roles: str):
    def check(user: UserContext | None = Depends(get_current_user_optional)) -> None:
        if user is None:
            if strict_auth_enabled():
                raise HTTPException(status_code=401, detail="Authentication required.")
        elif user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions.")

    return check


def require_rate_limit(bucket: str = "default", *, max_requests: int = 60, window_seconds: int = 60):
    def _dep(request: Request) -> None:
        client_ip = request.client.host if request.client else "unknown"
        key = f"{bucket}:{client_ip}"
        now = time.monotonic()
        cutoff = now - window_seconds
        recent = [ts for ts in _RATE_BUCKETS[key] if ts > cutoff]
        if len(recent) >= max_requests:
            raise HTTPException(status_code=429, detail=f"Rate limit exceeded ({max_requests} req/{window_seconds}s).")
        recent.append(now)
        _RATE_BUCKETS[key] = recent

    return _dep


def record_audit_log(
    username: str,
    role: str,
    action: str,
    resource: str,
    status_code: int = 200,
    details: dict[str, Any] | None = None,
) -> None:
    entry = {
        "username": username,
        "role": role,
        "action": action,
        "resource": resource,
        "status_code": int(status_code),
        "details_json": details or {},
        "created_at": _utc_now(),
    }
    _MEM_AUDITS.append(entry)
    if len(_MEM_AUDITS) > 500:
        del _MEM_AUDITS[0]

    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                sess.add(AuditLogDB(**entry))
                sess.commit()
        except SQLAlchemyError:
            pass


def list_audit_logs(*, limit: int = 50) -> list[dict[str, Any]]:
    if is_postgres_available():
        try:
            with get_session_factory()() as sess:
                rows = (
                    sess.execute(select(AuditLogDB).order_by(AuditLogDB.audit_id.desc()).limit(limit))
                    .scalars()
                    .all()
                )
                return [
                    {
                        "audit_id": r.audit_id,
                        "username": r.username,
                        "role": r.role,
                        "action": r.action,
                        "resource": r.resource,
                        "status_code": r.status_code,
                        "details": r.details_json,
                        "created_at": r.created_at,
                    }
                    for r in rows
                ]
        except SQLAlchemyError:
            pass
    return list(reversed(_MEM_AUDITS))[:limit]
