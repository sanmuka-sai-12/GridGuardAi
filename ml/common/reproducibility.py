"""Deterministic seeding and runtime provenance snapshots."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import importlib
from pathlib import Path
import random
import subprocess
from typing import Any

import numpy as np


def set_global_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_runtime_provenance(project_root: Path) -> dict[str, Any]:
    deps: dict[str, str] = {}
    for pkg in ("numpy", "pandas", "scipy", "sklearn", "xgboost", "lightgbm", "catboost", "joblib", "duckdb", "pyarrow"):
        try:
            deps[pkg] = str(getattr(importlib.import_module(pkg), "__version__", "unknown"))
        except ImportError:
            deps[pkg] = "not_installed"
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project_root, text=True).strip()
        branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=project_root, text=True).strip()
    except Exception:
        commit, branch = "unknown", "unknown"
    return {"git_branch": branch, "git_commit": commit, "dependencies": deps}
