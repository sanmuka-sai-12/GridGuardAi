"""CLI: Inspect v5.2 dataset contracts, split shapes, and missingness statistics."""

from __future__ import annotations

import json

from ml.common.config_loader import load_all_task_contracts, load_ml_config
from ml.data_access.modelready_reader import load_task_splits


def main() -> None:
    cfg = load_ml_config()
    contracts = load_all_task_contracts(cfg)
    report: dict[str, dict] = {}
    for tid, contract in sorted(contracts.items()):
        if contract.readiness_status == "RESEARCH_ONLY" or tid == "renewable_derived_hourly":
            report[tid] = {"status": contract.readiness_status, "features": len(contract.approved_features)}
            continue
        tr, va, te = load_task_splits(cfg, contract)
        report[tid] = {
            "status": contract.readiness_status,
            "target": contract.target_column,
            "units": contract.units,
            "train_rows": int(len(tr)),
            "val_rows": int(len(va)),
            "test_rows": int(len(te)),
            "approved_features": len(contract.approved_features),
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
