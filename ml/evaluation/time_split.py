"""Chronological expanding-window split generator for M8 backtesting."""

from __future__ import annotations

import pandas as pd


def generate_expanding_windows(
    df: pd.DataFrame,
    timestamp_col: str,
    *,
    n_folds: int = 3,
    min_train_ratio: float = 0.45,
) -> list[tuple[int, pd.DataFrame, pd.DataFrame]]:
    """Split time-ordered DataFrame into ``n_folds`` non-overlapping expanding train/eval folds."""
    ordered = df.sort_values(timestamp_col).reset_index(drop=True)
    n = len(ordered)
    start_eval = int(n * min_train_ratio)
    remaining = n - start_eval
    fold_size = max(remaining // n_folds, 50)

    folds: list[tuple[int, pd.DataFrame, pd.DataFrame]] = []
    for k in range(n_folds):
        tr_end = start_eval + k * fold_size
        ev_end = n if k == n_folds - 1 else min(tr_end + fold_size, n)
        if tr_end < 50 or ev_end <= tr_end:
            continue
        train_fold = ordered.iloc[:tr_end].copy()
        eval_fold = ordered.iloc[tr_end:ev_end].copy()
        if pd.to_datetime(train_fold[timestamp_col]).max() >= pd.to_datetime(eval_fold[timestamp_col]).min():
            # Trim boundary equal timestamps cleanly if any duplicates
            cutoff = pd.to_datetime(eval_fold[timestamp_col]).min()
            train_fold = train_fold[pd.to_datetime(train_fold[timestamp_col]) < cutoff].copy()
        if len(train_fold) >= 30 and len(eval_fold) >= 20:
            folds.append((k + 1, train_fold, eval_fold))
    return folds
