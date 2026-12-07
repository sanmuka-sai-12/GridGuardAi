"""Unified EnergyPredictor inference interface across all 11 active ML tasks (M10)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ml.common.config_loader import load_all_task_contracts, load_ml_config
from ml.common.exceptions import InvalidInputError
from ml.common.schemas import MLConfig
from ml.inference.input_validator import coerce_to_dataframe, prepare_inference_dataframe
from ml.inference.model_loader import load_verified_artifact
from ml.inference.output_schema import build_prediction_response
from ml.registry.model_registry import get_registry_entry
from ml.uncertainty.intervals import predict_intervals_from_bundle


class EnergyPredictor:
    """Production prediction interface supporting point, interval, and anomaly inference."""

    def __init__(self, task_id: str, cfg: MLConfig | None = None) -> None:
        self.task_id = task_id
        self.cfg = cfg or load_ml_config()
        self.contracts = load_all_task_contracts(self.cfg)
        if task_id not in self.contracts:
            raise InvalidInputError(f"Unknown task_id: {task_id!r}")
        if self.contracts[task_id].readiness_status == "RESEARCH_ONLY":
            raise InvalidInputError(
                f"Task {task_id!r} is marked RESEARCH_ONLY and blocked from production serving."
            )
        self.contract = self.contracts[task_id]
        self._meta: dict[str, Any] | None = None
        self._model: Any = None
        self._interval_bundle: dict[str, Any] | None = None
        self._solar_pred: EnergyPredictor | None = None
        self._wind_pred: EnergyPredictor | None = None

    def load_model(self) -> "EnergyPredictor":
        """Load and SHA-256-verify point and interval model artifacts from registry."""
        self._meta = get_registry_entry(self.task_id, self.cfg)
        if self.task_id == "renewable_derived_hourly":
            self._solar_pred = EnergyPredictor("solar_generation_hourly", self.cfg).load_model()
            self._wind_pred = EnergyPredictor("wind_generation_hourly", self.cfg).load_model()
            return self

        art_path = self.cfg.project_root / self._meta["artifact_path"]
        self._model = load_verified_artifact(art_path, self._meta.get("artifact_sha256"))
        if self._meta.get("interval_artifact_path"):
            int_path = self.cfg.project_root / self._meta["interval_artifact_path"]
            self._interval_bundle = load_verified_artifact(int_path, self._meta.get("interval_sha256"))
        return self

    def _ensure_loaded(self) -> None:
        if self._meta is None:
            self.load_model()

    def get_metadata(self) -> dict[str, Any]:
        """Return full provenance, schema, and validation/test metrics metadata."""
        self._ensure_loaded()
        assert self._meta is not None
        return dict(self._meta)

    def validate_input(self, payload: pd.DataFrame | dict[str, Any] | list[dict[str, Any]]) -> tuple[pd.DataFrame, list[str]]:
        """Validate input records/DataFrame and materialize deterministic M3 features."""
        self._ensure_loaded()
        assert self._meta is not None
        if self.task_id == "renewable_derived_hourly":
            df = coerce_to_dataframe(payload)
            return df, []
        return prepare_inference_dataframe(payload, self.contract, self._meta["feature_columns"])

    def predict(self, payload: pd.DataFrame | dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any]:
        """Run deterministic point prediction (or anomaly scoring) on single row or batch."""
        return self._predict_core(payload, include_intervals=False)

    def predict_interval(self, payload: pd.DataFrame | dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any]:
        """Run prediction including calibrated P10/P50/P90 uncertainty bounds."""
        return self._predict_core(payload, include_intervals=True)

    def _predict_core(
        self,
        payload: pd.DataFrame | dict[str, Any] | list[dict[str, Any]],
        *,
        include_intervals: bool,
    ) -> dict[str, Any]:
        self._ensure_loaded()
        assert self._meta is not None

        if self.task_id == "renewable_derived_hourly":
            assert self._solar_pred is not None and self._wind_pred is not None
            raw_df = coerce_to_dataframe(payload)
            # Call component predictors independently; pass appropriate feature slices cleanly
            s_out = self._solar_pred._predict_core(raw_df, include_intervals=include_intervals)
            w_out = self._wind_pred._predict_core(raw_df, include_intervals=include_intervals)
            preds = []
            for sp, wp in zip(s_out["predictions"], w_out["predictions"]):
                p50 = float(sp["prediction"]) + float(wp["prediction"])
                rec: dict[str, Any] = {
                    "prediction": round(p50, 4),
                    "solar_component_mw": sp["prediction"],
                    "wind_component_mw": wp["prediction"],
                }
                if include_intervals and "p10" in sp and "p10" in wp:
                    s_lo = max(float(sp["p50"]) - float(sp["p10"]), 0.0)
                    s_hi = max(float(sp["p90"]) - float(sp["p50"]), 0.0)
                    w_lo = max(float(wp["p50"]) - float(wp["p10"]), 0.0)
                    w_hi = max(float(wp["p90"]) - float(wp["p50"]), 0.0)
                    rec["p10"] = round(max(p50 - float(np.sqrt(s_lo ** 2 + w_lo ** 2)), 0.0), 4)
                    rec["p50"] = round(p50, 4)
                    rec["p90"] = round(max(p50 + float(np.sqrt(s_hi ** 2 + w_hi ** 2)), rec["p10"]), 4)
                preds.append(rec)
            return build_prediction_response(
                task_id=self.task_id,
                model_name=self._meta["model_name"],
                model_version=self._meta["model_version"],
                dataset_version=self._meta["dataset_version"],
                units=self._meta["units"],
                predictions=preds,
                warnings=list(dict.fromkeys(s_out["warnings"] + w_out["warnings"])),
            )

        aug_df, warnings = self.validate_input(payload)

        if self.task_id == "anomaly_battery_microgrid":
            bundle = self._model
            stat_det = bundle["statistical_detector"]
            iso_pipe = bundle["isolation_forest"]
            fcols = bundle["feature_columns"]
            X = aug_df[fcols].to_numpy(dtype=float)

            z_scores, stat_flags, stat_reasons = stat_det.score_and_explain(aug_df)
            iso_flags = iso_pipe.predict(X) == -1
            iso_scores = -iso_pipe.decision_function(X)
            combined_flag = iso_flags | stat_flags
            scores = np.round(0.6 * np.clip((iso_scores + 0.3) / 0.6, 0.0, 1.0) + 0.4 * np.clip(z_scores / 10.0, 0.0, 1.0), 4)
            ts_col = self.contract.timestamp_column
            preds = []
            for i in range(len(aug_df)):
                fl = bool(combined_flag[i])
                sc = float(scores[i])
                sev = "NONE" if not fl else ("HIGH" if sc >= 0.75 else "MEDIUM")
                reason = stat_reasons[i] if stat_flags[i] else ("IF_MULTIVARIATE_OUTLIER" if iso_flags[i] else "NORMAL")
                preds.append({
                    "timestamp": str(aug_df[ts_col].iloc[i]) if ts_col in aug_df.columns else None,
                    "entity_id": "microgrid_ess_01",
                    "anomaly_score": sc,
                    "anomaly_flag": fl,
                    "severity": sev,
                    "reason": reason,
                    "is_confirmed_fault": False,
                })
            return build_prediction_response(
                task_id=self.task_id,
                model_name=self._meta["model_name"],
                model_version=self._meta["model_version"],
                dataset_version=self._meta["dataset_version"],
                units=self._meta["units"],
                predictions=preds,
                warnings=warnings,
            )

        # Standard regression forecasting / SOH task
        point = np.asarray(self._model.predict(aug_df), dtype=float)
        if include_intervals and self._interval_bundle is not None:
            method = self._meta.get("interval_method") or self._interval_bundle.get("selected_method", "conformal_point")
            p10, p50, p90 = predict_intervals_from_bundle(aug_df, self._model, self._interval_bundle, method=method)
            preds = [
                {
                    "prediction": round(float(point[i]), 4),
                    "p10": round(float(p10[i]), 4),
                    "p50": round(float(p50[i]), 4),
                    "p90": round(float(p90[i]), 4),
                }
                for i in range(len(aug_df))
            ]
        else:
            preds = [{"prediction": round(float(point[i]), 4)} for i in range(len(aug_df))]

        return build_prediction_response(
            task_id=self.task_id,
            model_name=self._meta["model_name"],
            model_version=self._meta["model_version"],
            dataset_version=self._meta["dataset_version"],
            units=self._meta["units"],
            predictions=preds,
            warnings=warnings,
        )
