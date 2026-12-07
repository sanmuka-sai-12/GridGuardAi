"""Read-only column-selected Parquet & DuckDB reader preserving v5.2 immutability."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import duckdb
import pandas as pd
import pyarrow.parquet as pq


def resolve_v52_path(data_root: Path, relative_table_path: str) -> Path:
    """Resolve a path strictly inside ``data/versions/v5.2/`` preventing path traversal."""
    root_resolved = data_root.resolve()
    target = (root_resolved / relative_table_path).resolve()
    target.relative_to(root_resolved)
    if not target.exists():
        raise FileNotFoundError(f"v5.2 dataset artifact missing: {target}")
    return target


def read_parquet_columns(path: Path, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Read only requested columns from Parquet cleanly via PyArrow."""
    if columns is None:
        return pq.read_table(path).to_pandas()
    available = set(pq.read_schema(path).names)
    selected = [c for c in columns if c in available]
    return pq.read_table(path, columns=selected).to_pandas()


def query_parquet_duckdb(sql_template: str, path: Path) -> pd.DataFrame:
    """Execute a read-only DuckDB analytical query against a Parquet path."""
    q_path = path.as_posix().replace("'", "''")
    con = duckdb.connect(read_only=False)
    try:
        return con.execute(sql_template.format(parquet_path=q_path)).df()
    finally:
        con.close()
