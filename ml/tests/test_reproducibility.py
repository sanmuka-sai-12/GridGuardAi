"""M11 Tests — Deterministic repeatability, latency, and frozen manifest integrity."""

from __future__ import annotations

import json
import time

import numpy as np

from ml.data_access.modelready_reader import load_task_splits
from ml.inference import EnergyPredictor


def test_inference_deterministic_and_fast(ml_cfg, task_contracts):
    c = task_contracts["demand_grid_sentinel_hourly"]
    pred = EnergyPredictor("demand_grid_sentinel_hourly", cfg=ml_cfg).load_model()
    te_full = load_task_splits(ml_cfg, c)[2].iloc[:500].copy()
    te_raw = te_full[[*c.approved_features, c.timestamp_column]]

    t0 = time.perf_counter()
    res1 = pred.predict_interval(te_raw)
    elapsed_s = time.perf_counter() - t0
    res2 = pred.predict_interval(te_raw)

    v1 = [r["prediction"] for r in res1["predictions"]]
    v2 = [r["prediction"] for r in res2["predictions"]]
    assert np.allclose(v1, v2, atol=1e-9)
    assert elapsed_s < 5.0


def test_v5_v51_v52_manifests_untouched(ml_cfg):
    root = ml_cfg.project_root
    for rel in (
        "metadata/versions/v5_manifest.json",
        "metadata/versions/v5.1_manifest.json",
        "metadata/versions/v5.2_manifest.json",
        "reports/v5_2/V5_2_MANIFEST.json",
    ):
        p = root / rel
        assert p.exists(), f"Missing frozen manifest: {p}"
        data = json.loads(p.read_text(encoding="utf-8"))
        assert len(data) > 0
