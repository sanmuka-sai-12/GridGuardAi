"""Dataset versioning, immutable v1 manifest freezing, and SHA-256 verification."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from data_platform.config import load_pipeline_config
from data_platform.discovery.scanner import compute_sha256_streaming

V1_LABEL = "v1 — uncorrected baseline with known semantic and temporal limitations."
VOLATILE_METADATA_COLS: frozenset[str] = frozenset({"pipeline_run_id"})


class _Sha256StreamSink:
    """Minimal writable binary sink feeding Arrow IPC bytes directly into SHA-256."""

    def __init__(self) -> None:
        self._h = hashlib.sha256()
        self._pos = 0
        self.closed = False

    def write(self, data: Any) -> int:
        mv = memoryview(data)
        self._h.update(mv)
        n = len(mv)
        self._pos += n
        return n

    def tell(self) -> int:
        return self._pos

    def flush(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    def hexdigest(self) -> str:
        return self._h.hexdigest()


def _compute_parquet_content_sha256(fp: Path, exclude_cols: frozenset[str] = VOLATILE_METADATA_COLS) -> str:
    """Hash canonical Arrow schema and batch payload, excluding volatile runtime metadata columns."""
    pf = pq.ParquetFile(fp)
    schema = pf.schema_arrow
    for idx in reversed(range(len(schema))):
        if schema.field(idx).name in exclude_cols:
            schema = schema.remove(idx)
    schema = schema.remove_metadata()
    keep_cols = [f.name for f in schema]

    sink = _Sha256StreamSink()
    with pa.ipc.new_stream(pa.PythonFile(sink, mode="w"), schema) as writer:
        if keep_cols and pf.metadata.num_rows > 0:
            for batch in pf.iter_batches(columns=keep_cols, batch_size=65536):
                writer.write_batch(pa.RecordBatch.from_arrays(batch.columns, schema=schema))
        else:
            # Preserve schema + exact row count even if no non-volatile columns exist
            sink.write(f"__rows__:{pf.metadata.num_rows}".encode("utf-8"))
    return sink.hexdigest()


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _git_state(project_root: Path) -> dict[str, Any]:
    try:
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project_root, stderr=subprocess.DEVNULL, text=True).strip()
        porcelain = subprocess.check_output(["git", "status", "--porcelain"], cwd=project_root, stderr=subprocess.DEVNULL, text=True)
        diff_bytes = subprocess.check_output(["git", "diff"], cwd=project_root, stderr=subprocess.DEVNULL)
        diff_hash = hashlib.sha256(diff_bytes).hexdigest()
        return {"commit_sha": sha, "dirty_working_tree": bool(porcelain.strip()), "working_tree_diff_hash": diff_hash}
    except (OSError, subprocess.SubprocessError):
        return {"commit_sha": None, "dirty_working_tree": None, "working_tree_diff_hash": None}


def _schema_fingerprint(arrow_schema: Any) -> str:
    sig = "|".join(f"{f.name}:{f.type}" for f in arrow_schema)
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]


def generate_v1_manifest(
    project_root: Path | None = None,
    output_path: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Freeze immutable SHA-256, size, row-count, and split-boundary manifest for v1 datasets."""
    return generate_version_manifest(dataset_version="v1", project_root=project_root, output_path=output_path, overwrite=overwrite)


def generate_version_manifest(
    dataset_version: str = "v1",
    project_root: Path | None = None,
    output_path: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Freeze SHA-256, size, row-count, and split-boundary manifest for a dataset version."""
    cfg = load_pipeline_config(project_root=project_root, dataset_version=dataset_version)
    root = cfg.project_root
    target = output_path or (root / "metadata" / "versions" / f"{dataset_version}_manifest.json")
    if target.exists() and not overwrite:
        raise FileExistsError(f"Frozen manifest already exists: {target}; pass overwrite=True only for intentional creation.")
    target.parent.mkdir(parents=True, exist_ok=True)

    layers = {
        "silver": cfg.silver_dir,
        "gold": cfg.gold_dir,
        "features": cfg.features_dir,
        "model_ready": cfg.model_ready_dir,
        "quarantine": cfg.quarantine_dir,
    }

    artifacts: list[dict[str, Any]] = []
    for layer_name, layer_dir in layers.items():
        if not layer_dir.exists():
            continue
        for fp in sorted(layer_dir.rglob("*.parquet")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(root).as_posix()
            pf = pq.ParquetFile(fp)
            artifacts.append({
                "relative_path": rel,
                "layer": layer_name,
                "sha256": compute_sha256_streaming(fp, chunk_size=cfg.checksum_chunk_size_bytes),
                "content_sha256": _compute_parquet_content_sha256(fp),
                "file_size_bytes": int(fp.stat().st_size),
                "row_count": int(pf.metadata.num_rows),
                "column_count": int(pf.metadata.num_columns),
                "schema_fingerprint": _schema_fingerprint(pf.schema_arrow),
            })

    split_boundaries: dict[str, Any] = {}
    if cfg.model_ready_dir.exists():
        for task_dir in sorted(p for p in cfg.model_ready_dir.iterdir() if p.is_dir()):
            task_info: dict[str, Any] = {}
            for split_name in ("train", "val", "test"):
                sp = task_dir / f"{split_name}.parquet"
                if sp.exists():
                    pf = pq.ParquetFile(sp)
                    cols = [f.name for f in pf.schema_arrow]
                    ts_col = next((c for c in ("timestamp_hour", "timestamp", "date") if c in cols), None)
                    bounds: dict[str, Any] = {"rows": int(pf.metadata.num_rows)}
                    if ts_col and pf.metadata.num_rows > 0:
                        tbl = pq.read_table(sp, columns=[ts_col])
                        s = tbl.column(ts_col).to_pandas()
                        bounds["min_timestamp"] = str(s.min())
                        bounds["max_timestamp"] = str(s.max())
                    task_info[split_name] = bounds
            if task_info:
                split_boundaries[task_dir.name] = task_info

    baseline_metrics: dict[str, Any] | str = "pending_from_project_lead"
    if cfg.model_ready_report_json.exists():
        try:
            mr = json.loads(cfg.model_ready_report_json.read_text(encoding="utf-8"))
            if isinstance(mr, dict) and isinstance(mr.get("tasks"), list):
                baseline_metrics = {
                    t.get("task_name"): t.get("baselines", "pending_from_project_lead")
                    for t in mr["tasks"]
                    if isinstance(t, dict) and t.get("task_name")
                }
        except (OSError, json.JSONDecodeError):
            baseline_metrics = "pending_from_project_lead"

    upstream_provenance: dict[str, Any] = {
        "source_registry_db": cfg.registry_db.relative_to(root).as_posix() if cfg.registry_db.exists() else None,
        "bronze_dir": cfg.bronze_dir.relative_to(root).as_posix(),
        "cleaned_dir": cfg.cleaned_dir.relative_to(root).as_posix(),
    }
    if dataset_version != "v1":
        v1_m = root / "metadata" / "versions" / "v1_manifest.json"
        if v1_m.exists():
            upstream_provenance["v1_manifest_sha256"] = compute_sha256_streaming(v1_m, chunk_size=cfg.checksum_chunk_size_bytes)

    manifest: dict[str, Any] = {
        "dataset_version": dataset_version,
        "label": V1_LABEL if dataset_version == "v1" else f"{dataset_version} — corrected dataset version (provisional where source tz/definitions unverified).",
        "generated_at": _utc_now(),
        "git": _git_state(root),
        "upstream_provenance": upstream_provenance,
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
        "split_boundaries": split_boundaries,
        "baseline_metrics": baseline_metrics,
        "known_semantic_limitations": [
            "india_demand_daily.parquet contains 33 duplicate date primary keys from many-to-many daily join.",
            "battery_features.parquet contains 30 cross-gap lag values across missing calendar days and used 1/15 hr throughput.",
            "battery_observations.parquet DELTA_ESS is stored energy (SOC/100*ESS_MAX), not step delta; site identity unverified.",
            "1h_ahead forecasting tasks include same-timestamp observed NASA POWER weather (nowcast/NWP-assisted assumption).",
            "NASA POWER hourly LST (UTC+05:00 at 78.48E) joined naively to demand timestamps without explicit tz metadata.",
            "National All-India demand/renewable features joined with Hyderabad-only proxy weather.",
            "diesel_fleet_daily.parquet mixes unflagged records with CHETNA prediction_flag S/PS/P and annual FY capacity.",
        ],
    }

    target.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def verify_version_manifest(
    dataset_version: str = "v1",
    project_root: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Verify that all artifacts for ``dataset_version`` match their frozen SHA-256 hashes and sizes."""
    cfg = load_pipeline_config(project_root=project_root, dataset_version=dataset_version)
    root = cfg.project_root
    src = manifest_path or (root / "metadata" / "versions" / f"{dataset_version}_manifest.json")
    if not src.exists():
        return {"status": "failed", "reason": f"Manifest not found: {src}", "verified_count": 0, "total_expected": 0, "mismatches": [], "missing": []}

    try:
        manifest = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"status": "failed", "reason": f"Malformed manifest JSON: {exc}", "verified_count": 0, "total_expected": 0, "mismatches": [], "missing": []}

    if not isinstance(manifest, dict):
        return {"status": "failed", "reason": "Malformed manifest: root must be a JSON object", "verified_count": 0, "total_expected": 0, "mismatches": [], "missing": []}
    if manifest.get("dataset_version") != dataset_version:
        return {"status": "failed", "reason": f"Manifest dataset_version mismatch: expected {dataset_version!r}, got {manifest.get('dataset_version')!r}", "verified_count": 0, "total_expected": 0, "mismatches": [], "missing": []}

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or len(artifacts) == 0:
        return {"status": "failed", "reason": "Manifest contains no artifacts", "verified_count": 0, "total_expected": 0, "mismatches": [], "missing": []}

    declared_count = manifest.get("artifact_count")
    if declared_count is not None and int(declared_count) != len(artifacts):
        return {"status": "failed", "reason": f"Manifest artifact_count ({declared_count}) != len(artifacts) ({len(artifacts)})", "verified_count": 0, "total_expected": len(artifacts), "mismatches": [], "missing": []}

    missing: list[str] = []
    mismatches: list[dict[str, Any]] = []
    runtime_metadata_only_diffs: list[dict[str, Any]] = []
    verified = 0
    exact_matches = 0
    content_equivalent = 0

    for item in artifacts:
        if not isinstance(item, dict) or not {"relative_path", "sha256", "file_size_bytes"}.issubset(item.keys()):
            return {"status": "failed", "reason": "Malformed artifact entry in manifest", "verified_count": verified, "total_expected": len(artifacts), "mismatches": mismatches, "missing": missing}
        rel = str(item["relative_path"])
        fp = root / rel
        if not fp.exists():
            missing.append(rel)
            continue
        actual_sha = compute_sha256_streaming(fp, chunk_size=cfg.checksum_chunk_size_bytes)
        actual_size = int(fp.stat().st_size)
        if actual_sha != item["sha256"] or actual_size != int(item["file_size_bytes"]):
            expected_content_sha = item.get("content_sha256")
            if expected_content_sha:
                actual_content_sha = _compute_parquet_content_sha256(fp)
                if actual_content_sha == expected_content_sha:
                    verified += 1
                    content_equivalent += 1
                    runtime_metadata_only_diffs.append({
                        "relative_path": rel,
                        "reason": "volatile_runtime_metadata_only",
                        "content_sha256": actual_content_sha,
                    })
                    continue
                mismatches.append({
                    "relative_path": rel,
                    "expected_sha256": item["sha256"],
                    "actual_sha256": actual_sha,
                    "expected_content_sha256": expected_content_sha,
                    "actual_content_sha256": actual_content_sha,
                })
            else:
                mismatches.append({
                    "relative_path": rel,
                    "expected_sha256": item["sha256"],
                    "actual_sha256": actual_sha,
                })
        else:
            verified += 1
            exact_matches += 1

    status = "passed" if (not missing and not mismatches) else "failed"
    return {
        "status": status,
        "dataset_version": dataset_version,
        "manifest_path": str(src),
        "verified_count": verified,
        "exact_match_count": exact_matches,
        "content_equivalent_count": content_equivalent,
        "total_expected": len(artifacts),
        "missing": missing,
        "mismatches": mismatches,
        "runtime_metadata_only_diffs": runtime_metadata_only_diffs,
    }


def verify_v1_manifest(
    project_root: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    """Verify that all v1 artifacts match their frozen SHA-256 hashes and sizes."""
    return verify_version_manifest(dataset_version="v1", project_root=project_root, manifest_path=manifest_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze or verify immutable dataset manifests.")
    parser.add_argument("--freeze-v1", action="store_true", help="Generate metadata/versions/v1_manifest.json.")
    parser.add_argument("--freeze-v2", action="store_true", help="Generate metadata/versions/v2_manifest.json.")
    parser.add_argument("--freeze", type=str, default=None, help="Generate manifest for a dataset version (e.g., v2, v3).")
    parser.add_argument("--verify-v1", action="store_true", help="Verify all v1 artifact SHA-256 hashes.")
    parser.add_argument("--verify", type=str, default=None, help="Verify all artifact SHA-256 hashes for a dataset version (e.g., v1, v2, v3).")
    parser.add_argument("--overwrite", action="store_true", help="Allow overwriting an existing manifest.")
    parser.add_argument("--project-root", type=Path, default=None)
    args = parser.parse_args()

    if args.freeze_v1:
        m = generate_v1_manifest(project_root=args.project_root, overwrite=args.overwrite)
        print(f"Froze v1 manifest: artifacts={m['artifact_count']}, path=metadata/versions/v1_manifest.json")
        return 0
    if args.freeze_v2:
        m = generate_version_manifest(dataset_version="v2", project_root=args.project_root, overwrite=args.overwrite)
        print(f"Froze v2 manifest: artifacts={m['artifact_count']}, path=metadata/versions/v2_manifest.json")
        return 0
    if args.freeze:
        m = generate_version_manifest(dataset_version=args.freeze, project_root=args.project_root, overwrite=args.overwrite)
        print(f"Froze {args.freeze} manifest: artifacts={m['artifact_count']}, path=metadata/versions/{args.freeze}_manifest.json")
        return 0
    if args.verify_v1:
        res = verify_v1_manifest(project_root=args.project_root)
        print(f"Verified v1 manifest: status={res['status']}, verified={res['verified_count']}/{res['total_expected']}")
        return 0 if res["status"] == "passed" else 1
    if args.verify:
        res = verify_version_manifest(dataset_version=args.verify, project_root=args.project_root)
        print(f"Verified {args.verify} manifest: status={res['status']}, verified={res['verified_count']}/{res['total_expected']}")
        return 0 if res["status"] == "passed" else 1
    parser.error("Specify --verify <version>, --verify-v1, --freeze-v1, or --freeze-v2")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
