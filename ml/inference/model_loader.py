"""Artifact loader with SHA-256 verification before deserializing joblib files (M10)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib

from ml.common.exceptions import ModelNotFoundError
from ml.common.reproducibility import sha256_file


def load_verified_artifact(path: Path, expected_sha256: str | None = None) -> Any:
    """Verify file existence & SHA-256 integrity (when provided) before ``joblib.load``."""
    if not path.exists():
        raise ModelNotFoundError(f"Model artifact not found: {path}")
    if expected_sha256 is not None:
        actual = sha256_file(path)
        if actual != expected_sha256:
            raise ModelNotFoundError(
                f"SHA-256 mismatch for {path.name}: expected {expected_sha256[:12]}..., got {actual[:12]}..."
            )
    return joblib.load(path)
