"""Base connector utilities, Bronze path mapping, and retry helpers."""

from __future__ import annotations

from contextlib import contextmanager
import logging
import os
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator, TypeVar

from data_platform.config import PipelineConfig
from data_platform.discovery.scanner import SourceFileRecord
from data_platform.ingestion.models import IngestionResult

T = TypeVar("T")


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def resolve_bronze_target_dir(config: PipelineConfig, record: SourceFileRecord) -> Path:
    """Map a source file record cleanly into ``data/bronze/<domain>/...``."""
    rel = Path(record.relative_path)
    parts = rel.parts
    # Strip leading data/raw or data/reference
    if len(parts) >= 2 and parts[0] == "data" and parts[1] in {"raw", "reference"}:
        sub_parts = parts[2:-1]
    else:
        sub_parts = parts[:-1]

    if record.dataset_family == "simbench":
        return config.bronze_dir / "simbench"
    if record.dataset_family in {"solar_equipment", "wind_equipment", "diesel_equipment"}:
        return config.bronze_dir / "equipment" / record.dataset_family
    if sub_parts and sub_parts[0] == "india":
        return config.bronze_dir.joinpath(*sub_parts)
    if sub_parts:
        return config.bronze_dir / "india" / Path(*sub_parts)
    return config.bronze_dir / "unknown"


def ensure_within_directory(path: Path, base_dir: Path) -> Path:
    """Validate that ``path`` resolves inside ``base_dir`` (prevent path traversal)."""
    resolved_base = base_dir.resolve()
    resolved_path = path.resolve()
    if not resolved_path.is_relative_to(resolved_base):
        raise ValueError(f"Path {path} escapes approved directory {base_dir}")
    return resolved_path


@contextmanager
def atomic_output_path(target: Path) -> Iterator[Path]:
    """Yield a temporary sibling path and atomically replace ``target`` on success."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        yield tmp_path
        if not tmp_path.exists():
            raise FileNotFoundError(f"Temporary output not created: {tmp_path}")
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_text(target: Path, content: str, encoding: str = "utf-8") -> None:
    """Write text atomically via a temporary file and ``os.replace``."""
    with atomic_output_path(target) as tmp_path:
        tmp_path.write_text(content, encoding=encoding)


def sanitize_name(value: str) -> str:
    """Sanitize a sheet or file component for Windows-safe filenames."""
    cleaned = "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in value)
    return cleaned.strip("._") or "sheet"


def run_with_retries(
    fn: Callable[[], T],
    max_retries: int = 2,
    logger: logging.Logger | None = None,
    label: str = "",
) -> T:
    """Execute ``fn`` with simple retry handling for transient I/O errors."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except (OSError, PermissionError) as exc:
            last_exc = exc
            if attempt < max_retries:
                if logger:
                    logger.warning("retrying_io label=%s attempt=%d error=%s", label, attempt + 1, exc)
                time.sleep(0.2 * (attempt + 1))
    assert last_exc is not None
    raise last_exc


class BaseConnector(ABC):
    """Abstract interface for all Milestone 2 ingestion connectors."""

    def __init__(self, config: PipelineConfig, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger

    @abstractmethod
    def ingest(self, record: SourceFileRecord) -> list[IngestionResult]:
        """Ingest ``record`` into the Bronze layer and return standardized results."""
