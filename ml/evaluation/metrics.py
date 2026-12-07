"""Standard regression evaluation metrics with degenerate-target safeguards."""

from __future__ import annotations

import numpy as np


def safe_r2(y_true: np.ndarray, y_pred: np.ndarray) -> float | None:
    """Compute R-squared, returning None if target variance is effectively zero."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    mask = np.isfinite(yt) & np.isfinite(yp)
    yt, yp = yt[mask], yp[mask]
    if len(yt) < 2:
        return None
    sst = float(np.sum((yt - np.mean(yt)) ** 2))
    if sst <= 1e-12:
        return None
    sse = float(np.sum((yt - yp) ** 2))
    return float(1.0 - sse / sst)


def compute_regression_metrics(
    y_true,
    y_pred,
    *,
    mape_floor: float | None = None,
) -> dict[str, float | int | None]:
    """Compute MAE, RMSE, R², MBE, sMAPE, conditional MAPE, and MaxAbsError."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_pred, dtype=float)
    mask = np.isfinite(yt) & np.isfinite(yp)
    yt, yp = yt[mask], yp[mask]
    n = int(len(yt))
    if n == 0:
        return {
            "n_samples": 0,
            "mae": None,
            "rmse": None,
            "r2": None,
            "mbe": None,
            "smape_pct": None,
            "mape_pct": None,
            "max_abs_error": None,
        }

    err = yp - yt
    abs_err = np.abs(err)
    mae = float(np.mean(abs_err))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    mbe = float(np.mean(err))
    r2 = safe_r2(yt, yp)
    denom_smape = np.abs(yt) + np.abs(yp)
    smape = float(
        np.mean(np.where(denom_smape > 1e-9, 200.0 * abs_err / np.maximum(denom_smape, 1e-9), 0.0))
    )

    if mape_floor is None:
        # Meaningful positive floor avoiding near-zero inflation
        pos = np.abs(yt[np.abs(yt) > 1e-6])
        floor = float(max(np.quantile(pos, 0.05), 1e-3)) if len(pos) > 0 else 1e-3
    else:
        floor = float(mape_floor)
    nz_mask = np.abs(yt) >= floor
    mape = float(np.mean(abs_err[nz_mask] / np.abs(yt[nz_mask])) * 100.0) if np.any(nz_mask) else None

    return {
        "n_samples": n,
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2": round(r2, 6) if r2 is not None else None,
        "mbe": round(mbe, 4),
        "smape_pct": round(smape, 4),
        "mape_pct": round(mape, 4) if mape is not None else None,
        "max_abs_error": round(float(np.max(abs_err)), 4),
    }
