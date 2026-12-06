"""End-to-end table DAG construction from Silver through ModelReady."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def build_table_lineage_dag(
    project_root: Path,
    reference_version: str = "v5.1",
) -> dict[str, Any]:
    """Build directed table edges across Silver, Gold, Feature Store, and ModelReady."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_dir = project_root / "metadata" / "versions" / reference_version
    qual_dir = project_root / "data" / "versions" / reference_version / "quality_reports"

    silver_lin = json.loads((meta_dir / "silver_lineage.json").read_text(encoding="utf-8"))
    gold_lin = json.loads((meta_dir / "gold_lineage.json").read_text(encoding="utf-8"))
    feat_lin = json.loads((meta_dir / "features_lineage.json").read_text(encoding="utf-8"))
    mr_report = json.loads((qual_dir / "model_ready_report.json").read_text(encoding="utf-8"))

    edges: list[dict[str, str]] = []
    silver_nodes = {Path(str(o["silver_path"])).name for o in silver_lin.get("outputs", [])}
    gold_nodes: set[str] = set()
    feature_nodes: set[str] = set()
    model_ready_tasks: set[str] = set()

    for item in silver_lin.get("outputs", []):
        dst = Path(str(item["silver_path"])).name
        for src in item.get("source_files", []):
            edges.append({"from_layer": "raw", "from_node": str(src), "to_layer": "silver", "to_node": dst})

    orphan_gold: list[str] = []
    for item in gold_lin.get("outputs", []):
        dst = Path(str(item["gold_path"])).name
        gold_nodes.add(dst)
        srcs = [Path(str(s)).name for s in item.get("sources", [])]
        if not srcs:
            orphan_gold.append(dst)
        for src in srcs:
            edges.append({"from_layer": "silver", "from_node": src, "to_layer": "gold", "to_node": dst})

    orphan_features: list[str] = []
    for item in feat_lin.get("feature_datasets", []):
        dst = Path(str(item["feature_path"])).name
        feature_nodes.add(dst)
        srcs = [Path(str(s)).name for s in item.get("sources", [])]
        if not srcs:
            orphan_features.append(dst)
        for src in srcs:
            edges.append({"from_layer": "gold", "from_node": src, "to_layer": "feature_store", "to_node": dst})

    orphan_tasks: list[str] = []
    for task in mr_report.get("tasks", []):
        t_name = str(task.get("task_name", ""))
        model_ready_tasks.add(t_name)
        src_feat = Path(str(task.get("source_feature_file") or task.get("source_feature_table") or "")).name
        if not src_feat:
            orphan_tasks.append(t_name)
        else:
            edges.append({"from_layer": "feature_store", "from_node": src_feat, "to_layer": "model_ready", "to_node": t_name})

    return {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "node_counts": {
            "silver": len(silver_nodes),
            "gold": len(gold_nodes),
            "feature_store": len(feature_nodes),
            "model_ready": len(model_ready_tasks),
        },
        "edge_count": len(edges),
        "orphans": {
            "gold": orphan_gold,
            "feature_store": orphan_features,
            "model_ready": orphan_tasks,
        },
        "edges": edges,
    }
