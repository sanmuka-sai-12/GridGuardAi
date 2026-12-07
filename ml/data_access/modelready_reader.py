"""Contract-enforced task dataset loader supporting ModelReady splits & feature tables."""

from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

from ml.common.exceptions import MLContractError
from ml.common.schemas import MLConfig, TaskContract
from ml.common.validation import (
    validate_chronological_splits,
    validate_contract_columns,
    validate_group_splits,
)
from ml.data_access.parquet_reader import read_parquet_columns, resolve_v52_path


def _split_chronological(df: pd.DataFrame, ts_col: str, train_ratio: float, val_ratio: float) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    df_s = df.sort_values(ts_col).reset_index(drop=True)
    n = len(df_s)
    tr_end = max(1, int(n * train_ratio))
    va_end = max(tr_end + 1, int(n * (train_ratio + val_ratio)))
    if va_end >= n:
        va_end = n - 1
        tr_end = max(1, va_end - 1)
    return df_s.iloc[:tr_end].copy(), df_s.iloc[tr_end:va_end].copy(), df_s.iloc[va_end:].copy()


def _load_daily_peak_features(df: pd.DataFrame) -> pd.DataFrame:
    """Engineer strictly past-only peak demand lags & rolling stats in memory (read-only on Parquet)."""
    out = df.sort_values("date").reset_index(drop=True).copy()
    out["date"] = pd.to_datetime(out["date"])
    pk = pd.to_numeric(out["peak_demand_mw"], errors="coerce")
    out["peak_lag_1d"] = pk.shift(1)
    out["peak_lag_7d"] = pk.shift(7)
    out["peak_lag_14d"] = pk.shift(14)
    out["peak_rolling_7d_mean"] = pk.shift(1).rolling(7, min_periods=7).mean()
    out["peak_rolling_7d_std"] = pk.shift(1).rolling(7, min_periods=7).std(ddof=0)
    out["peak_rolling_30d_mean"] = pk.shift(1).rolling(30, min_periods=30).mean()
    return out.dropna(subset=["peak_lag_1d", "peak_lag_7d", "peak_lag_14d", "peak_rolling_7d_mean", "peak_rolling_30d_mean", "peak_demand_mw"]).reset_index(drop=True)


def _load_daily_energy_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.sort_values("date").reset_index(drop=True).copy()
    out["date"] = pd.to_datetime(out["date"])
    req = ["lag_1d", "lag_7d", "lag_14d", "rolling_7d_mean_7", "rolling_30d_mean_30", "total_energy_mu"]
    return out.dropna(subset=[c for c in req if c in out.columns]).reset_index(drop=True)


def _load_ceew_city_features(df: pd.DataFrame, *, city: str = "Bareilly") -> pd.DataFrame:
    sub = df[df["city"] == city].sort_values("timestamp").reset_index(drop=True).copy()
    sub["timestamp"] = pd.to_datetime(sub["timestamp"])
    req = ["energy_lag_1h", "energy_lag_24h", "energy_lag_168h", "energy_rolling_mean_24h", "total_energy_kwh"]
    return sub.dropna(subset=[c for c in req if c in sub.columns]).reset_index(drop=True)


_FEATURE_TRANSFORMS: dict[str, Callable[[pd.DataFrame], pd.DataFrame]] = {
    "demand_daily_peak_mw": _load_daily_peak_features,
    "demand_daily_energy_mu": _load_daily_energy_features,
    "feeder_ceew_bareilly": lambda df: _load_ceew_city_features(df, city="Bareilly"),
}


def load_task_splits(
    cfg: MLConfig,
    contract: TaskContract,
    *,
    feature_builder_fn: Callable[[pd.DataFrame, TaskContract], pd.DataFrame] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load validated train, val, and test DataFrames adhering strictly to TaskContract."""
    if contract.readiness_status == "RESEARCH_ONLY":
        raise MLContractError(f"Task '{contract.task_id}' is RESEARCH_ONLY and excluded from standard training.")

    needed_cols = list(dict.fromkeys([
        *([contract.timestamp_column] if contract.timestamp_column else []),
        *([contract.group_split_column] if contract.group_split_column else []),
        *contract.approved_features,
        *([contract.target_column] if contract.target_column else []),
    ]))

    if contract.source_type == "model_ready_splits":
        base_dir = resolve_v52_path(cfg.data_root, contract.physical_source_table)
        tr = read_parquet_columns(base_dir / "train.parquet", needed_cols)
        va = read_parquet_columns(base_dir / "val.parquet", needed_cols)
        te = read_parquet_columns(base_dir / "test.parquet", needed_cols)
    elif contract.source_type == "feature_parquet":
        src_p = resolve_v52_path(cfg.data_root, contract.physical_source_table)
        full = read_parquet_columns(src_p)
        if contract.task_id in _FEATURE_TRANSFORMS:
            full = _FEATURE_TRANSFORMS[contract.task_id](full)
        if feature_builder_fn is not None:
            full = feature_builder_fn(full, contract)
        if contract.timestamp_column is None:
            raise MLContractError(f"[{contract.task_id}] Chronological split requires timestamp_column")
        tr, va, te = _split_chronological(full, contract.timestamp_column, contract.train_ratio, contract.val_ratio)
    else:
        raise MLContractError(f"[{contract.task_id}] Unsupported source_type: {contract.source_type}")

    if feature_builder_fn is not None and contract.source_type == "model_ready_splits":
        tr = feature_builder_fn(tr, contract)
        va = feature_builder_fn(va, contract)
        te = feature_builder_fn(te, contract)

    require_tgt = contract.target_column is not None and contract.task_type != "derived_aggregation"
    for split_df in (tr, va, te):
        validate_contract_columns(split_df, contract, require_target=require_tgt)

    if contract.split_strategy == "cell_group" and contract.group_split_column:
        validate_group_splits(tr, va, te, contract.group_split_column, task_id=contract.task_id)
    elif contract.timestamp_column:
        validate_chronological_splits(tr, va, te, contract.timestamp_column, task_id=contract.task_id)

    return tr, va, te
