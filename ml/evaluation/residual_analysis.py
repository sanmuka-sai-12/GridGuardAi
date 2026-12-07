"""Residual diagnostics: bias, lag autocorrelation, heteroscedasticity, worst episodes."""

from __future__ import annotations

import numpy as np
import pandas as pd


def analyze_residuals(pred_df: pd.DataFrame) -> dict[str, float | int | None]:
    """Compute distributional & autocorrelation diagnostics on residual = y_pred - y_true."""
    yt = pred_df["y_true"].to_numpy(dtype=float)
    yp = pred_df["y_pred"].to_numpy(dtype=float)
    res = yp - yt
    abs_res = np.abs(res)
    n = len(res)
    if n < 10:
        return {"n_samples": n}

    lag1_corr = float(np.corrcoef(res[:-1], res[1:])[0, 1]) if np.std(res) > 1e-9 else 0.0
    lag24_corr = float(np.corrcoef(res[:-24], res[24:])[0, 1]) if (n > 48 and np.std(res) > 1e-9) else None

    # Heteroscedasticity: correlation between |residual| and |y_pred|, plus top-quartile/bottom-quartile ratio
    hetero_corr = float(np.corrcoef(abs_res, np.abs(yp))[0, 1]) if (np.std(abs_res) > 1e-9 and np.std(yp) > 1e-9) else 0.0
    q25, q75 = np.quantile(yp, [0.25, 0.75])
    low_mae = float(np.mean(abs_res[yp <= q25])) if np.any(yp <= q25) else None
    high_mae = float(np.mean(abs_res[yp >= q75])) if np.any(yp >= q75) else None
    hetero_ratio = (high_mae / max(low_mae, 1e-6)) if (low_mae is not None and high_mae is not None) else None

    return {
        "n_samples": int(n),
        "mean_bias": round(float(np.mean(res)), 4),
        "median_bias": round(float(np.median(res)), 4),
        "std_residual": round(float(np.std(res)), 4),
        "p95_abs_error": round(float(np.quantile(abs_res, 0.95)), 4),
        "p99_abs_error": round(float(np.quantile(abs_res, 0.99)), 4),
        "max_abs_error": round(float(np.max(abs_res)), 4),
        "lag1_residual_autocorr": round(lag1_corr, 4) if np.isfinite(lag1_corr) else 0.0,
        "lag24_residual_autocorr": round(lag24_corr, 4) if (lag24_corr is not None and np.isfinite(lag24_corr)) else None,
        "heteroscedasticity_corr_abs_err_vs_pred": round(hetero_corr, 4) if np.isfinite(hetero_corr) else 0.0,
        "high_vs_low_quartile_mae_ratio": round(hetero_ratio, 4) if hetero_ratio is not None else None,
    }
