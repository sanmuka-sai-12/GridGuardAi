"""Unified M9 Research & Development experiment runner + latency/memory benchmarks."""

from __future__ import annotations

import json
import time
import tracemalloc
from typing import Any

import joblib
import pandas as pd

from ml.common.config_loader import ensure_ml_artifact_dirs, load_all_task_contracts, load_ml_config
from ml.common.logging import get_ml_logger
from ml.common.reproducibility import collect_runtime_provenance, set_global_seed
from ml.common.schemas import MLConfig
from ml.data_access.modelready_reader import load_task_splits
from ml.features import build_task_features
from ml.research.ablation import run_feature_ablation
from ml.research.error_analysis import investigate_solar_extreme_p90
from ml.research.feature_importance import compute_task_feature_importance
from ml.research.generalization import run_battery_soh_research
from ml.research.robustness import run_robustness_stress_tests
from ml.training.train_baseline import REGRESSION_TASK_BOUNDS

LOGGER = get_ml_logger("ml.research.run_research")


def _benchmark_inference_resources(cfg: MLConfig, tid: str, test_df: pd.DataFrame, model) -> dict[str, Any]:
    """Measure single-row latency (ms), 1,000-row batch latency (ms), peak RAM (MB), and disk size."""
    row1 = test_df.iloc[[0]]
    batch_df = test_df.iloc[: min(1000, len(test_df))]

    # Warmup
    _ = model.predict(row1)

    t0 = time.perf_counter()
    for _ in range(25):
        _ = model.predict(row1)
    single_ms = (time.perf_counter() - t0) * 1000.0 / 25.0

    tracemalloc.start()
    t1 = time.perf_counter()
    _ = model.predict(batch_df)
    batch_ms = (time.perf_counter() - t1) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    artifact = cfg.models_dir / f"{tid}_best.joblib"
    size_mb = round(artifact.stat().st_size / (1024 * 1024), 4) if artifact.exists() else 0.0
    return {
        "task_id": tid,
        "artifact_size_mb": size_mb,
        "single_row_latency_ms": round(single_ms, 3),
        "batch_1k_latency_ms": round(batch_ms * (1000.0 / max(len(batch_df), 1)), 3),
        "peak_infer_tracemalloc_mb": round(peak_bytes / (1024 * 1024), 3),
    }


def run_m9_research(cfg: MLConfig | None = None) -> dict[str, Any]:
    """Execute all 7 required M9 R&D investigations across GridGuardAI tasks."""
    cfg = cfg or load_ml_config()
    set_global_seed(cfg.random_seed)
    ensure_ml_artifact_dirs(cfg)
    (cfg.metrics_dir / "research").mkdir(parents=True, exist_ok=True)

    contracts = load_all_task_contracts(cfg)
    importance_out: dict[str, Any] = {}
    ablation_out: dict[str, Any] = {}
    robustness_out: dict[str, Any] = {}
    benchmarks_out: list[dict[str, Any]] = []

    ablation_tasks = {
        "solar_generation_hourly",
        "wind_generation_hourly",
        "demand_grid_sentinel_hourly",
        "demand_nldc_hourly",
        "feeder_godishala_hourly",
    }
    stress_tasks = {
        "demand_grid_sentinel_hourly",
        "solar_generation_hourly",
        "wind_generation_hourly",
        "battery_soh_rw",
        "feeder_ceew_bareilly",
    }

    for tid in REGRESSION_TASK_BOUNDS:
        contract = contracts[tid]
        LOGGER.info("Running M9 research probes for task=%s", tid)
        train_raw, val_raw, test_raw = load_task_splits(cfg, contract)
        test_df, _, _ = build_task_features(test_raw, contract, include_engineered=True)
        model = joblib.load(cfg.models_dir / f"{tid}_best.joblib")

        importance_out[tid] = compute_task_feature_importance(
            model, test_raw, contract, n_repeats=4, random_state=cfg.random_seed, n_jobs=cfg.n_jobs
        )
        if tid in ablation_tasks:
            ablation_out[tid] = run_feature_ablation(
                train_raw, test_raw, contract, random_state=cfg.random_seed, n_jobs=cfg.n_jobs
            )
        if tid in stress_tasks:
            robustness_out[tid] = run_robustness_stress_tests(
                model, train_raw, test_raw, contract, random_state=cfg.random_seed
            )
        benchmarks_out.append(_benchmark_inference_resources(cfg, tid, test_df, model))

    # Specialized deep dives
    s_tr, _, s_te = load_task_splits(cfg, contracts["solar_generation_hourly"])
    solar_p90 = investigate_solar_extreme_p90(cfg, s_tr, s_te, contracts["solar_generation_hourly"])

    b_tr, b_va, b_te = load_task_splits(cfg, contracts["battery_soh_rw"])
    battery_soh = run_battery_soh_research(
        b_tr, b_va, b_te, contracts["battery_soh_rw"], random_state=cfg.random_seed, n_jobs=cfg.n_jobs
    )

    summary = {
        "stage": "M9_RESEARCH_AND_DEVELOPMENT",
        "provenance": collect_runtime_provenance(cfg.project_root),
        "feature_importance": importance_out,
        "feature_ablation": ablation_out,
        "robustness": robustness_out,
        "solar_extreme_p90_investigation": solar_p90,
        "battery_soh_research": battery_soh,
        "computational_benchmarks": benchmarks_out,
    }
    (cfg.metrics_dir / "research" / "m9_research_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    LOGGER.info("M9 research suite complete.")
    return summary


if __name__ == "__main__":
    out = run_m9_research()
    print("Solar P90 summary:", json.dumps(out["solar_extreme_p90_investigation"]["model_p90_comparison"], indent=2))
    print("Benchmarks:", json.dumps(out["computational_benchmarks"], indent=2))
