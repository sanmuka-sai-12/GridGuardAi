"""CLI: Run M8 evaluation/backtesting and M9 research investigations."""

from __future__ import annotations

from ml.common.config_loader import load_ml_config
from ml.common.logging import get_ml_logger
from ml.evaluation.model_comparison import run_m8_evaluation
from ml.research import run_m9_research

LOGGER = get_ml_logger("ml.scripts.evaluate_all")


def main() -> None:
    cfg = load_ml_config()
    LOGGER.info("=== Stage M8: Evaluation & Backtesting ===")
    run_m8_evaluation(cfg)
    LOGGER.info("=== Stage M9: Research & Development ===")
    run_m9_research(cfg)
    LOGGER.info("M8 + M9 complete.")


if __name__ == "__main__":
    main()
