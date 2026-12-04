"""PostgreSQL SQLAlchemy engine and session management."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from data_platform.logging_utils import format_sanitized_exception, get_logger, redact_secrets

SCHEMAS: tuple[str, ...] = (
    "metadata",
    "pipeline",
    "quality",
    "catalog",
    "energy",
    "gridguard",
)

DEFAULT_POSTGRES_PORT = 5433
DEFAULT_CONNECT_TIMEOUT_SECONDS = 5

_logger = get_logger("gridguard.db.session")


def _parse_int_env(name: str, default: int, *, min_value: int, max_value: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer for {name}: {raw!r}") from exc
    if value < min_value or (max_value is not None and value > max_value):
        bound = f"{min_value}..{max_value}" if max_value is not None else f">= {min_value}"
        raise ValueError(f"{name} must be {bound}, got {value}")
    return value


def get_connect_timeout() -> int:
    """Return validated PostgreSQL connection timeout in seconds."""
    return _parse_int_env(
        "POSTGRES_CONNECT_TIMEOUT",
        DEFAULT_CONNECT_TIMEOUT_SECONDS,
        min_value=1,
        max_value=300,
    )


def get_database_url(project_root: Path | None = None) -> str:
    """Resolve and validate PostgreSQL ``DATABASE_URL`` from environment or ``.env``."""
    root = project_root or Path(__file__).resolve().parents[2]
    env_file = root / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)

    raw_url = os.getenv("DATABASE_URL")
    if raw_url is not None and raw_url.strip():
        try:
            parsed = make_url(raw_url.strip())
        except ArgumentError as exc:
            raise ValueError(f"Invalid DATABASE_URL: {redact_secrets(str(exc))}") from None
        return parsed.render_as_string(hide_password=False)

    user = (os.getenv("POSTGRES_USER") or "gridguard_admin").strip()
    password = os.getenv("POSTGRES_PASSWORD")
    host = (os.getenv("POSTGRES_HOST") or "localhost").strip()
    port = _parse_int_env("POSTGRES_PORT", DEFAULT_POSTGRES_PORT, min_value=1, max_value=65535)
    db = (os.getenv("POSTGRES_DB") or "gridguard").strip()

    if not user:
        raise ValueError("POSTGRES_USER must not be empty.")
    if not host:
        raise ValueError("POSTGRES_HOST must not be empty.")
    if not db:
        raise ValueError("POSTGRES_DB must not be empty.")
    if password is None or not password.strip():
        raise ValueError("POSTGRES_PASSWORD (or DATABASE_URL) must be set and non-empty.")

    url_obj = URL.create(
        drivername="postgresql+psycopg",
        username=user,
        password=password,
        host=host,
        port=port,
        database=db,
    )
    return url_obj.render_as_string(hide_password=False)


def get_migration_database_url(project_root: Path | None = None) -> str:
    """Resolve dedicated migration URL (``ALEMBIC_DATABASE_URL`` / ``MIGRATION_DATABASE_URL``) with safe fallback."""
    root = project_root or Path(__file__).resolve().parents[2]
    env_file = root / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)

    for env_key in ("ALEMBIC_DATABASE_URL", "MIGRATION_DATABASE_URL"):
        raw_url = os.getenv(env_key)
        if raw_url is not None and raw_url.strip():
            try:
                parsed = make_url(raw_url.strip())
            except ArgumentError as exc:
                raise ValueError(f"Invalid {env_key}: {redact_secrets(str(exc))}") from None
            return parsed.render_as_string(hide_password=False)

    return get_database_url(project_root=project_root)


@lru_cache(maxsize=4)
def _get_cached_engine(resolved_url: str, connect_timeout: int) -> Engine:
    url_obj = make_url(resolved_url)
    kwargs: dict[str, Any] = {"pool_pre_ping": True, "future": True}
    if url_obj.get_backend_name() == "postgresql":
        kwargs["connect_args"] = {"connect_timeout": connect_timeout}
    return create_engine(url_obj, **kwargs)


def get_engine(database_url: str | None = None, connect_timeout: int | None = None) -> Engine:
    """Resolve database URL and return a bounded cached SQLAlchemy engine."""
    resolved_url = database_url.strip() if isinstance(database_url, str) and database_url.strip() else get_database_url()
    timeout = connect_timeout if connect_timeout is not None else get_connect_timeout()
    return _get_cached_engine(resolved_url, timeout)


def clear_engine_cache() -> None:
    """Clear cached SQLAlchemy engines (primarily for tests)."""
    _get_cached_engine.cache_clear()


def get_session_factory(database_url: str | None = None, connect_timeout: int | None = None) -> sessionmaker:
    """Return a SQLAlchemy sessionmaker bound to the PostgreSQL engine."""
    engine = get_engine(database_url, connect_timeout=connect_timeout)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def is_postgres_available(database_url: str | None = None) -> bool:
    """Return True if PostgreSQL accepts a connection and ``SELECT 1`` succeeds."""
    try:
        engine = get_engine(database_url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except (SQLAlchemyError, ValueError, OSError) as exc:
        _logger.warning("postgres_unavailable error=%s", format_sanitized_exception(exc))
        return False
