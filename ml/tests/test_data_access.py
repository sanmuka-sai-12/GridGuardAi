"""M11 Tests — Data access, config loading, and ModelReady contract coverage."""

from __future__ import annotations

from ml.data_access.modelready_reader import load_task_splits


def test_all_12_task_contracts_load(task_contracts):
    assert len(task_contracts) == 12
    assert task_contracts["diesel_and_simbench_research_only"].readiness_status == "RESEARCH_ONLY"
    assert task_contracts["demand_grid_sentinel_hourly"].readiness_status == "READY"
    assert task_contracts["battery_soh_rw"].readiness_status == "READY"


def test_modelready_splits_nonempty_and_valid(ml_cfg, task_contracts):
    for tid, contract in task_contracts.items():
        if contract.readiness_status == "RESEARCH_ONLY" or tid == "renewable_derived_hourly":
            continue
        tr, va, te = load_task_splits(ml_cfg, contract)
        assert len(tr) > 0 and len(va) > 0 and len(te) > 0
        for col in contract.approved_features:
            assert col in tr.columns and col in va.columns and col in te.columns
        assert contract.target_column in tr.columns
