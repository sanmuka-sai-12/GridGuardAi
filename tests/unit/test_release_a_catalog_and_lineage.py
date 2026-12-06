"""Release A unit tests for Centralized Dataset Catalog (Imp 1) and Data Lineage (Imp 2)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from data_platform.catalog import build_release_a_catalog
from data_platform.config import load_pipeline_config
from data_platform.lineage import build_and_validate_lineage


def test_release_a_catalog_completeness(tmp_path: Path) -> None:
    cfg = load_pipeline_config(dataset_version="v5.2")
    out_dir = tmp_path / "catalog"
    res = build_release_a_catalog(cfg, reference_version="v5.1", output_dir=out_dir, sync_postgres=False)

    assert res["counts"]["source_registry"] == 33
    assert res["counts"]["dataset_catalog"] >= 120
    assert res["counts"]["column_dictionary"] > 3000
    assert res["counts"]["dataset_relationships"] >= 45

    for fname in (
        "dataset_catalog.csv",
        "source_registry.csv",
        "column_dictionary.csv",
        "dataset_relationships.csv",
        "dataset_quality_summary.csv",
    ):
        fpath = out_dir / fname
        assert fpath.exists()
        with fpath.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
            assert len(rows) > 0


def test_release_a_lineage_dag_zero_orphans(tmp_path: Path) -> None:
    cfg = load_pipeline_config(dataset_version="v5.2")
    lin_dir = tmp_path / "lineage"
    res = build_and_validate_lineage(cfg, reference_version="v5.1", output_dir=lin_dir, sync_postgres=False)

    assert res["status"] == "PASS"
    assert res["missing_sha256_count"] == 0
    assert res["node_counts"] == {"silver": 67, "gold": 24, "feature_store": 10, "model_ready": 8}
    assert res["orphans"] == {"gold": [], "feature_store": [], "model_ready": []}
    assert res["transformations_registered"] == 6

    tx = json.loads((lin_dir / "transformation_registry.json").read_text(encoding="utf-8"))
    assert all(len(t["code_sha256"]) == 64 for t in tx["transformations"])
