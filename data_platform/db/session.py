"""PostgreSQL SQLAlchemy engine and session management."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import sessionmaker

SCHEMAS: tuple[str, ...] = (
    "metadata",
    "pipeline",
    "quality",
    "catalog",
    "energy",
    "gridguard",
)


def get_database_url(project_root: Path | None = None) -> str:
    """Resolve PostgreSQL ``DATABASE_URL`` from environment or ``.env``."""
    root = project_root or Path(__file__).resolve().parents[2]
    env_file = root / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)

    url = os.getenv("DATABASE_URL")
    if url:
        return url

    user = os.getenv("POSTGRES_USER", "gridguard_admin")
    password = os.getenv("POSTGRES_PASSWORD", "")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "gridguard")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db}"


@lru_cache(maxsize=4)
def get_engine(database_url: str | None = None) -> Engine:
    """Create a cached SQLAlchemy engine."""
    url = database_url or get_database_url()
    return create_engine(url, pool_pre_ping=True, future=True)


def get_session_factory(database_url: str | None = None) -> sessionmaker:
    """Return a SQLAlchemy sessionmaker bound to the PostgreSQL engine."""
    engine = get_engine(database_url)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def is_postgres_available(database_url: str | None = None) -> bool:
    """Return True if PostgreSQL accepts a connection and ``SELECT 1`` succeeds."""
    try:
        engine = get_engine(database_url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
