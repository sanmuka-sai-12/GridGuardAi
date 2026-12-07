"""CLI: Verify M3 engineered features and leakage checks across all active tasks."""

from __future__ import annotations

import json

from ml.common.config_loader import load_all_task_contracts, load_ml_config
from ml.data_access.modelready_reader import load_task_splits
from ml.features import build_task_features


def main() -> None:
    cfg = load_ml_config()
    contracts = load_all_task_contracts(cfg)
    summary: dict[str, dict] = {}
    for tid, contract in sorted(contracts.items()):
        if contract.readiness_status == "RESEARCH_ONLY" or tid == "renewable_derived_hourly":
            continue
        tr, va, te = load_task_splits(cfg, contract)
        _, cols_tr, man = build_task_features(tr, contract, include_engineered=True)
        _, cols_va, _ = build_task_features(va, contract, include_engineered=True)
        _, cols_te, _ = build_task_features(te, contract, include_engineered=True)
        assert cols_tr == cols_va == cols_te
        summary[tid] = man
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
