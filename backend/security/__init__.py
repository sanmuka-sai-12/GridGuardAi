"""Security, authentication, RBAC, rate limiting, and audit logging."""

from backend.security.auth import (
    ROLE_PERMISSIONS,
    VALID_ROLES,
    UserContext,
    authenticate_user,
    create_access_token,
    ensure_user_exists,
    get_current_user_optional,
    get_current_user_required,
    record_audit_log,
    require_rate_limit,
    require_role,
)

__all__ = [
    "VALID_ROLES",
    "ROLE_PERMISSIONS",
    "UserContext",
    "ensure_user_exists",
    "authenticate_user",
    "create_access_token",
    "get_current_user_optional",
    "get_current_user_required",
    "require_role",
    "require_rate_limit",
    "record_audit_log",
]
