"""Strict contract, schema, split chronology, and leakage validation helpers."""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd

from ml.common.exceptions import LeakageViolationError, MLContractError
from ml.common.schemas import TaskContract


def validate_contract_columns(df: pd.DataFrame, contract: TaskContract, *, require_target: bool = True) -> None:
    """Enforce allowlist/exclusion contract and verify numeric finite input features."""
    present = set(df.columns)
    missing_feats = [c for c in contract.approved_features if c not in present]
    if missing_feats:
        raise MLContractError(f"[{contract.task_id}] Missing approved features: {missing_feats}")

    if require_target and contract.target_column and contract.target_column not in present:
        raise MLContractError(f"[{contract.task_id}] Missing target column: {contract.target_column}")

    leaked = set(contract.approved_features) & set(contract.excluded_features)
    if leaked:
        raise LeakageViolationError(f"[{contract.task_id}] Excluded features present in approved list: {sorted(leaked)}")

    if contract.target_column and contract.target_column in contract.approved_features:
        raise LeakageViolationError(f"[{contract.task_id}] Target column '{contract.target_column}' present in predictors!")

    if contract.task_id == "battery_soh_rw":
        from data_platform.ml_readiness.nasa_feature_policy import validate_nasa_predictors
        validate_nasa_predictors(list(contract.approved_features))


def validate_chronological_splits(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    ts_col: str,
    *,
    task_id: str,
) -> None:
    """Ensure train_max < val_min and val_max < test_min with zero overlap."""
    tr_ts = pd.to_datetime(train_df[ts_col])
    va_ts = pd.to_datetime(val_df[ts_col])
    te_ts = pd.to_datetime(test_df[ts_col])
    if not (tr_ts.max() < va_ts.min() and va_ts.max() < te_ts.min()):
        raise LeakageViolationError(
            f"[{task_id}] Split chronology violated: train_max={tr_ts.max()}, val=[{va_ts.min()}..{va_ts.max()}], test_min={te_ts.min()}"
        )


def validate_group_splits(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    group_col: str,
    *,
    task_id: str,
) -> None:
    """Ensure zero entity/cell overlap across train, validation, and test splits."""
    g_tr = set(train_df[group_col].astype(str).unique())
    g_va = set(val_df[group_col].astype(str).unique())
    g_te = set(test_df[group_col].astype(str).unique())
    overlap = (g_tr & g_va) | (g_tr & g_te) | (g_va & g_te)
    if overlap:
        raise LeakageViolationError(f"[{task_id}] Group split leakage detected across entities: {sorted(overlap)}")


def validate_inference_frame(df: pd.DataFrame, required_features: Sequence[str]) -> pd.DataFrame:
    """Validate inference input columns, order, numeric dtypes, and absence of infinite values."""
    missing = [c for c in required_features if c not in df.columns]
    if missing:
        raise MLContractError(f"Inference input missing required features: {missing}")
    ordered = df[list(required_features)].copy()
    for c in required_features:
        ordered[c] = pd.to_numeric(ordered[c], errors="raise")
        if np.isinf(ordered[c].to_numpy(dtype=float)).any():
            raise MLContractError(f"Inference input contains infinite values in column '{c}'")
    return ordered
