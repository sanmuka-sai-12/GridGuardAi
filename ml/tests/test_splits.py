"""M11 Tests — Chronological & cell-group split non-overlap and expanding backtest safety."""

from __future__ import annotations

import pandas as pd

from ml.data_access.modelready_reader import load_task_splits
from ml.evaluation.time_split import generate_expanding_windows


def test_chronological_splits_strictly_ordered(ml_cfg, task_contracts):
    for tid in ("demand_grid_sentinel_hourly", "solar_generation_hourly", "feeder_godishala_hourly"):
        c = task_contracts[tid]
        tr, va, te = load_task_splits(ml_cfg, c)
        ts = c.timestamp_column
        assert pd.to_datetime(tr[ts]).max() < pd.to_datetime(va[ts]).min()
        assert pd.to_datetime(va[ts]).max() < pd.to_datetime(te[ts]).min()


def test_battery_cell_groups_disjoint(ml_cfg, task_contracts):
    c = task_contracts["battery_soh_rw"]
    tr, va, te = load_task_splits(ml_cfg, c)
    gcol = c.group_split_column
    s_tr = set(tr[gcol].unique())
    s_va = set(va[gcol].unique())
    s_te = set(te[gcol].unique())
    assert s_tr.isdisjoint(s_va) and s_va.isdisjoint(s_te) and s_tr.isdisjoint(s_te)


def test_expanding_backtest_windows_strict_causality(ml_cfg, task_contracts):
    c = task_contracts["demand_daily_energy_mu"]
    tr, va, te = load_task_splits(ml_cfg, c)
    full = pd.concat([tr, va, te], ignore_index=True)
    folds = generate_expanding_windows(full, c.timestamp_column, n_folds=3)
    assert len(folds) == 3
    for _, tr_f, ev_f in folds:
        assert pd.to_datetime(tr_f[c.timestamp_column]).max() < pd.to_datetime(ev_f[c.timestamp_column]).min()
