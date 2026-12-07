"""CLI: Execute full deterministic training pipeline (M4 baselines -> M5 -> M6 -> M7 -> M10 registry)."""

from __future__ import annotations

from ml.common.config_loader import load_ml_config
from ml.common.logging import get_ml_logger
from ml.models.anomaly import run_m6_anomaly_detection
from ml.registry import build_model_registry
from ml.training.train_baseline import run_m4_baselines
from ml.training.train_classical import run_m5_advanced
from ml.uncertainty import run_m7_uncertainty

LOGGER = get_ml_logger("ml.scripts.train_all")


def main() -> None:
    cfg = load_ml_config()
    LOGGER.info("=== Stage M4: Baseline ML ===")
    run_m4_baselines(cfg)
    LOGGER.info("=== Stage M5: Advanced Classical ML ===")
    run_m5_advanced(cfg)
    LOGGER.info("=== Stage M6: Anomaly Detection ===")
    run_m6_anomaly_detection(cfg)
    LOGGER.info("=== Stage M7: Prediction Uncertainty ===")
    run_m7_uncertainty(cfg)
    LOGGER.info("=== Stage M10: Model Registry Build ===")
    reg = build_model_registry(cfg)
    LOGGER.info("Registered %d models cleanly into model_registry.json", reg["model_count"])


if __name__ == "__main__":
    main()
