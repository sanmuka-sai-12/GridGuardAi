"""Input validation and M3 on-the-fly feature computation for inference (M10)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ml.common.exceptions import InvalidInputError, LeakageViolationError
from ml.common.schemas import TaskContract
from ml.features import build_task_features


def coerce_to_dataframe(payload: pd.DataFrame | dict[str, Any] | list[dict[str, Any]]) -> pd.DataFrame:
    """Convert dict, list of dicts, or DataFrame cleanly into a copied pandas DataFrame."""
    if isinstance(payload, pd.DataFrame):
        df = payload.copy()
    elif isinstance(payload, dict):
        df = pd.DataFrame([payload])
    elif isinstance(payload, list):
        df = pd.DataFrame(payload)
    else:
        raise InvalidInputError(f"Unsupported inference payload type: {type(payload).__name__}")
    if len(df) == 0:
        raise InvalidInputError("Inference payload cannot be empty (0 rows).")
    return df


def prepare_inference_dataframe(
    payload: pd.DataFrame | dict[str, Any] | list[dict[str, Any]],
    contract: TaskContract,
    expected_features: list[str],
) -> tuple[pd.DataFrame, list[str]]:
    """Validate base contract columns, reject forbidden leakage columns, and build M3 features."""
    raw_df = coerce_to_dataframe(payload)
    warnings: list[str] = []

    forbidden = set(raw_df.columns) & set(contract.excluded_features)
    if forbidden:
        raise LeakageViolationError(
            f"[{contract.task_id}] Forbidden leakage columns passed at inference: {sorted(forbidden)}"
        )

    missing_base = [c for c in contract.approved_features if c not in raw_df.columns]
    if missing_base:
        raise InvalidInputError(
            f"[{contract.task_id}] Missing required input feature(s): {missing_base}"
        )

    # Check if caller omitted timestamp column when engineered solar geometry expects it
    ts_col = contract.timestamp_column
    if ts_col and ts_col not in raw_df.columns:
        if set(expected_features) <= set(raw_df.columns):
            warnings.append(f"Timestamp column {ts_col!r} absent; using precomputed engineered features directly.")
            aug_df = raw_df.copy()
        else:
            raise InvalidInputError(
                f"[{contract.task_id}] Timestamp column {ts_col!r} required to build M3 temporal/solar features."
            )
    else:
        aug_df, _, _ = build_task_features(raw_df, contract, include_engineered=True)

    missing_final = [c for c in expected_features if c not in aug_df.columns]
    if missing_final:
        raise InvalidInputError(f"[{contract.task_id}] Missing derived feature(s): {missing_final}")

    # Replace infinities cleanly with NaN so train-fit imputer handles them safely
    for c in expected_features:
        col_vals = pd.to_numeric(aug_df[c], errors="coerce")
        if np.isinf(col_vals.to_numpy(dtype=float)).any():
            warnings.append(f"Column {c!r} contained +/-inf; coerced to NaN for imputer handling.")
            col_vals = col_vals.replace([np.inf, -np.inf], np.nan)
        aug_df[c] = col_vals

    if aug_df[expected_features].isna().any().any():
        na_cols = [c for c in expected_features if aug_df[c].isna().any()]
        warnings.append(f"Missing values detected in {na_cols}; train-fit median imputer will fill them.")

    return aug_df, warnings
