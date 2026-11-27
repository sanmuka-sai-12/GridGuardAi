"""Milestone 3 schema discovery and DuckDB data profiling package."""

from data_platform.profiling.profiler import run_milestone3
from data_platform.profiling.schema_discovery import compute_schema_fingerprint, discover_table_schema

__all__ = [
    "compute_schema_fingerprint",
    "discover_table_schema",
    "run_milestone3",
]
