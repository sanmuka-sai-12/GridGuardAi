"""Data models for Milestone 2 ingestion results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class IngestionResult:
    """Standardized outcome returned by every GridGuard ingestion connector."""

    dataset_id: str
    source_file_id: str
    source_path: str
    file_hash: str
    ingestion_timestamp: str
    source_format: str
    detected_encoding: str
    detected_delimiter: str
    sheet_name: str
    row_count: int
    column_count: int
    ingestion_status: str
    bronze_output_path: str = ""
    metadata_output_path: str = ""
    duration_seconds: float = 0.0
    chunked: bool = False
    error_message: str = ""
    extra_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to JSON-serializable dictionary."""
        return asdict(self)
