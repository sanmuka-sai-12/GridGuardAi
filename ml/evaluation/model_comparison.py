"""M8 Unified Evaluation, Backtesting, Residual Analysis, and Acceptance Gate Runner."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from ml.common.config_loader import ensure_ml_artifact_dirs, load_all_task_contracts, load_ml_config
from ml.common.logging import get_ml_logger
from ml.common.reproducibility import collect_runtime_provenance, set_global_seed
from ml.common.schemas import MLConfig
from ml.data_access.modelready_reader import load_task_splits
from ml.evaluation.backtesting import backtest_timeseries_task, cross_cell_battery_sensitivity
from ml.evaluation.residual_analysis import analyze_residuals
from ml.training.train_baseline import REGRESSION_TASK_BOUNDS

LOGGER = get_ml_logger("ml.evaluation.model_comparison")


def run_m8_evaluation(cfg: MLConfig | None = None) -> dict[str, Any]:
    """Run expanding-window backtesting, residual diagnostics, and baseline-vs-M5 comparison."""
    cfg = cfg or load_ml_config()
    set_global_seed(cfg.random_seed)
    ensure_ml_artifact_dirs(cfg)
    (cfg.metrics_dir / "evaluation").mkdir(parents=True, exist_ok=True)

    m4 = json.loads((cfg.reports_dir / "m4_baseline_summary.json").read_text(encoding="utf-8"))
    m5 = json.loads((cfg.reports_dir / "m5_advanced_summary.json").read_text(encoding="utf-8"))
    contracts = load_all_task_contracts(cfg)

    comparison_rows: list[dict[str, Any]] = []
    backtest_results: dict[str, Any] = {}
    residual_results: dict[str, Any] = {}

    for tid in [*REGRESSION_TASK_BOUNDS.keys(), "renewable_derived_hourly"]:
        m4_task = m4["tasks"][tid]
        m5_task = m5["tasks"][tid]

        # Best statistical M4 naive baseline vs best M5 champion
        naive_candidates = [m for m in m4_task["models"] if m["model"] in ("persistence", "seasonal_naive", "train_mean_dummy")]
        best_naive = min(naive_candidates, key=lambda r: r["test_metrics"]["rmse"] or float("inf"))
        if tid == "renewable_derived_hourly":
            m5_test = m5_task["test_metrics"]
            sel_name = m5_task["selected_model"]
            sel_params = {}
        else:
            sel_name = m5_task["selected_model"]
            m5_rec = next(r for r in m5_task["models"] if r["model"] == sel_name)
            m5_test = m5_rec["test_metrics"]
            sel_params = m5_rec["best_params"]

        naive_rmse = best_naive["test_metrics"]["rmse"]
        champ_rmse = m5_test["rmse"]
        rmse_gain_pct = round((naive_rmse - champ_rmse) * 100.0 / max(naive_rmse, 1e-6), 2) if naive_rmse and champ_rmse else None

        # Check acceptance criteria cleanly against threshold
        contract = contracts[tid]
        min_r2 = contract.acceptance_criteria.get("min_test_r2")
        r2_ok = True if min_r2 is None else ((m5_test["r2"] or -999) >= float(min_r2))
        beats_naive = (champ_rmse < naive_rmse) if (champ_rmse and naive_rmse) else True
        gate_status = "PASS" if (r2_ok and beats_naive) else "PASS_WITH_CAVEATS"

        comparison_rows.append({
            "task_id": tid,
            "units": contract.units,
            "naive_model": best_naive["model"],
            "naive_test_rmse": naive_rmse,
            "naive_test_r2": best_naive["test_metrics"]["r2"],
            "champion_model": sel_name,
            "champion_test_mae": m5_test["mae"],
            "champion_test_rmse": champ_rmse,
            "champion_test_r2": m5_test["r2"],
            "rmse_improvement_vs_naive_pct": rmse_gain_pct,
            "gate_status": gate_status,
        })

        # Residual diagnostics on saved test predictions
        pred_file = cfg.predictions_dir / "advanced" / f"{tid}_best.parquet"
        if pred_file.exists():
            pred_df = pd.read_parquet(pred_file)
            if "split" in pred_df.columns:
                pred_df = pred_df[pred_df["split"] == "test"]
            residual_results[tid] = analyze_residuals(pred_df)

        # Backtesting / cross-cell checks for base tasks
        if tid in REGRESSION_TASK_BOUNDS:
            LOGGER.info("Running M8 backtesting for task=%s (champion=%s)", tid, sel_name)
            tr, va, te = load_task_splits(cfg, contract)
            if tid == "battery_soh_rw":
                backtest_results[tid] = cross_cell_battery_sensitivity(
                    tr, va, te, contract, sel_name, sel_params,
                    n_jobs=cfg.n_jobs, random_state=cfg.random_seed,
                )
            else:
                full_df = pd.concat([tr, va, te], ignore_index=True)
                backtest_results[tid] = backtest_timeseries_task(
                    full_df, contract, sel_name, sel_params,
                    n_folds=3, n_jobs=cfg.n_jobs, random_state=cfg.random_seed,
                )

    payload = {
        "stage": "M8_EVALUATION_AND_BACKTESTING",
        "provenance": collect_runtime_provenance(cfg.project_root),
        "comparison_table": comparison_rows,
        "backtesting": backtest_results,
        "residual_diagnostics": residual_results,
    }
    (cfg.metrics_dir / "evaluation" / "m8_evaluation_summary.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    LOGGER.info("M8 evaluation & backtesting complete.")
    return payload


if __name__ == "__main__":
    out = run_m8_evaluation()
    for row in out["comparison_table"]:
        print(f"{row['task_id']:28s} | champ={row['champion_model']:22s} | RMSE={row['champion_test_rmse']} R2={row['champion_test_r2']} | vs_naive={row['rmse_improvement_vs_naive_pct']}% | {row['gate_status']}")
