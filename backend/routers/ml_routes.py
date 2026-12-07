"""FastAPI routes exposing completed M0-M11 ML models, metrics, forecasts, SOH, and anomaly detection (UI-4)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from ml.common.config_loader import load_all_task_contracts, load_ml_config
from ml.common.exceptions import InvalidInputError
from ml.data_access.modelready_reader import load_task_splits
from ml.inference import EnergyPredictor
from ml.registry import list_registered_models

router = APIRouter(tags=["ml-forecasting"])


@lru_cache(maxsize=16)
def _cached_predictor(task_id: str) -> EnergyPredictor:
    return EnergyPredictor(task_id).load_model()


@router.get("/api/ml/models")
def api_list_ml_models() -> dict[str, Any]:
    reg = list_registered_models()
    models_out = []
    for tid, meta in reg.items():
        models_out.append({
            "task_id": tid,
            "task_type": meta.get("task_type"),
            "model_name": meta.get("model_name"),
            "model_version": meta.get("model_version"),
            "dataset_version": meta.get("dataset_version"),
            "target_column": meta.get("target_column"),
            "units": meta.get("units"),
            "readiness_status": meta.get("readiness_status"),
            "interval_method": meta.get("interval_method"),
            "val_metrics": meta.get("val_metrics"),
            "test_metrics": meta.get("test_metrics"),
            "uncertainty_coverage": meta.get("uncertainty_coverage"),
            "split_periods": meta.get("split_periods"),
            "artifact_sha256": str(meta.get("artifact_sha256", ""))[:16],
        })
    return {
        "count": len(models_out),
        "models": models_out,
        "calibration_notice": (
            "Measured test [P10, P90] coverage varies by series (e.g. ~74.7% solar overall / 56.6% daylight-only, "
            "75.4% NLDC demand, 77.8% wind); intervals represent empirical conformal bounds, not guaranteed 80% guarantees."
        ),
    }


@router.get("/api/ml/forecast/{task_id}")
def api_ml_forecast(
    task_id: str,
    horizon: int = Query(default=48, ge=6, le=336),
    offset: int = Query(default=0, ge=0, le=5000),
) -> dict[str, Any]:
    ml_cfg = load_ml_config()
    contracts = load_all_task_contracts(ml_cfg)
    if task_id not in contracts:
        raise HTTPException(status_code=404, detail=f"Unknown ML task_id={task_id!r}.")
    contract = contracts[task_id]
    if contract.readiness_status == "RESEARCH_ONLY":
        raise HTTPException(status_code=403, detail=f"Task {task_id!r} is RESEARCH_ONLY and blocked from serving.")
    if task_id == "anomaly_battery_microgrid":
        raise HTTPException(status_code=400, detail="Use GET /api/ml/anomaly for anomaly scoring.")

    try:
        predictor = _cached_predictor(task_id)
    except InvalidInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    meta = predictor.get_metadata()

    if task_id == "renewable_derived_hourly":
        _, _, s_te = load_task_splits(ml_cfg, contracts["solar_generation_hourly"])
        _, _, w_te = load_task_splits(ml_cfg, contracts["wind_generation_hourly"])
        s_ts = contracts["solar_generation_hourly"].timestamp_column or "timestamp_hour"
        w_ts = contracts["wind_generation_hourly"].timestamp_column or "timestamp_hour"
        merged = s_te.merge(
            w_te,
            left_on=s_ts,
            right_on=w_ts,
            suffixes=("_sol", "_wnd"),
        )
        start = min(offset, max(len(merged) - horizon, 0))
        sl = merged.iloc[start : start + horizon].copy()
        res = predictor.predict_interval(sl)
        ts_vals = sl[s_ts].astype(str).tolist()
        sol_t = contracts["solar_generation_hourly"].target_column
        wnd_t = contracts["wind_generation_hourly"].target_column
        s_col = f"{sol_t}_sol" if f"{sol_t}_sol" in sl.columns else sol_t
        w_col = f"{wnd_t}_wnd" if f"{wnd_t}_wnd" in sl.columns else wnd_t
        actuals = (sl[s_col].to_numpy(dtype=float) + sl[w_col].to_numpy(dtype=float)).tolist()
    else:
        _, _, te_df = load_task_splits(ml_cfg, contract)
        start = min(offset, max(len(te_df) - horizon, 0))
        sl = te_df.iloc[start : start + horizon].copy()
        ts_col = contract.timestamp_column
        ts_vals = sl[ts_col].astype(str).tolist() if ts_col and ts_col in sl.columns else [f"idx_{i}" for i in range(len(sl))]
        actuals = sl[contract.target_column].astype(float).tolist() if contract.target_column in sl.columns else [None] * len(sl)
        keep = [c for c in [*contract.approved_features, ts_col] if c and c in sl.columns]
        res = predictor.predict_interval(sl[keep])

    series = []
    residuals = []
    for i, pred in enumerate(res["predictions"]):
        act = actuals[i] if i < len(actuals) else None
        p50 = float(pred.get("p50", pred["prediction"]))
        res_err = round(float(act) - p50, 4) if act is not None else None
        if res_err is not None:
            residuals.append(res_err)
        series.append({
            "timestamp": ts_vals[i] if i < len(ts_vals) else str(i),
            "actual": round(float(act), 4) if act is not None else None,
            "prediction": pred["prediction"],
            "p10": pred.get("p10"),
            "p50": pred.get("p50", pred["prediction"]),
            "p90": pred.get("p90"),
            "residual": res_err,
            "solar_component_mw": pred.get("solar_component_mw"),
            "wind_component_mw": pred.get("wind_component_mw"),
        })

    slice_mae = round(float(np.mean(np.abs(residuals))), 4) if residuals else None
    slice_rmse = round(float(np.sqrt(np.mean(np.square(residuals)))), 4) if residuals else None
    return {
        "task_id": task_id,
        "model_name": meta.get("model_name"),
        "model_version": meta.get("model_version"),
        "dataset_version": meta.get("dataset_version"),
        "units": meta.get("units"),
        "data_origin": "chronological_test_split_prediction",
        "slice_metrics": {"n_points": len(series), "slice_mae": slice_mae, "slice_rmse": slice_rmse},
        "test_metrics": meta.get("test_metrics"),
        "val_metrics": meta.get("val_metrics"),
        "uncertainty_coverage": meta.get("uncertainty_coverage"),
        "split_periods": meta.get("split_periods"),
        "warnings": res.get("warnings", []),
        "series": series,
    }


@router.get("/api/ml/anomaly")
def api_ml_anomaly(limit: int = Query(default=120, ge=10, le=500)) -> dict[str, Any]:
    ml_cfg = load_ml_config()
    contracts = load_all_task_contracts(ml_cfg)
    contract = contracts["anomaly_battery_microgrid"]
    predictor = _cached_predictor("anomaly_battery_microgrid")
    _, _, te_df = load_task_splits(ml_cfg, contract)
    sl = te_df.iloc[:limit].copy()
    keep = [c for c in [*contract.approved_features, contract.timestamp_column] if c and c in sl.columns]
    res = predictor.predict(sl[keep])
    preds = res["predictions"]
    flagged = [p for p in preds if p["anomaly_flag"]]
    return {
        "task_id": "anomaly_battery_microgrid",
        "model_name": res["model_name"],
        "model_version": res["model_version"],
        "rows_evaluated": len(preds),
        "anomaly_count": len(flagged),
        "anomaly_rate_pct": round((len(flagged) / max(len(preds), 1)) * 100.0, 2),
        "records": preds,
        "metadata": predictor.get_metadata().get("test_metrics"),
    }


@router.get("/api/ml/soh")
def api_ml_soh(limit: int = Query(default=60, ge=5, le=200)) -> dict[str, Any]:
    return api_ml_forecast(task_id="battery_soh_rw", horizon=limit, offset=0)
