"""Recursive source file discovery, SHA-256 checksums, classification, and manifests."""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from data_platform.config import (
    ClassificationRule,
    PipelineConfig,
    is_symlink_or_junction,
    is_unsafe_source_path,
)

MANIFEST_FIELDS: tuple[str, ...] = (
    "source_file_id",
    "dataset_id",
    "relative_path",
    "file_name",
    "extension",
    "file_size_bytes",
    "modified_time",
    "sha256",
    "source_format",
    "discovery_time",
    "classification_status",
    "ingestion_status",
    "dataset_family",
    "is_duplicate_content",
    "duplicate_group_id",
)


@dataclass(frozen=True)
class SourceFileRecord:
    """Metadata record describing a discovered source file."""

    source_file_id: str
    dataset_id: str
    relative_path: str
    file_name: str
    extension: str
    file_size_bytes: int
    modified_time: str
    sha256: str
    source_format: str
    discovery_time: str
    classification_status: str
    ingestion_status: str
    dataset_family: str
    is_duplicate_content: bool = False
    duplicate_group_id: str = ""


def _utc_iso(timestamp: float | None = None) -> str:
    dt = (
        datetime.fromtimestamp(timestamp, tz=timezone.utc)
        if timestamp is not None
        else datetime.now(tz=timezone.utc)
    )
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


@lru_cache(maxsize=256)
def _compile_glob(pattern: str) -> re.Pattern[str]:
    """Compile a POSIX glob supporting ``**`` recursively on Python 3.11."""
    norm = pattern.replace("\\", "/").strip("/")
    i = 0
    parts: list[str] = ["^"]
    n = len(norm)
    while i < n:
        if norm[i : i + 3] == "**/":
            parts.append("(?:.*/)?")
            i += 3
        elif norm[i : i + 2] == "**":
            parts.append(".*")
            i += 2
        elif norm[i] == "*":
            parts.append("[^/]*")
            i += 1
        elif norm[i] == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(norm[i]))
            i += 1
    parts.append("$")
    return re.compile("".join(parts), flags=re.IGNORECASE)


def generate_source_file_id(relative_path: str) -> str:
    """Generate a stable deterministic ID from the normalized relative path."""
    norm = relative_path.replace("\\", "/")
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
    return f"src_{digest}"


def compute_sha256_streaming(file_path: Path, chunk_size: int = 1_048_576) -> str:
    """Compute SHA-256 hex digest using fixed-size binary streaming chunks."""
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be positive, got {chunk_size}")
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()


def _matches_exclude_pattern(relative_path: str, exclude_patterns: Iterable[str]) -> bool:
    norm = relative_path.replace("\\", "/")
    return any(_compile_glob(pattern).match(norm) for pattern in exclude_patterns)


def classify_source_file(
    relative_path: str,
    rules: Iterable[ClassificationRule],
) -> tuple[str, str, str]:
    """Match ``relative_path`` against rules; return (dataset_id, family, status)."""
    norm = relative_path.replace("\\", "/")
    for rule in rules:
        if _compile_glob(rule.pattern).match(norm):
            return rule.dataset_id, rule.dataset_family, "classified"

    stem = re.sub(r"[^a-zA-Z0-9]+", "_", Path(norm).stem).strip("_").lower() or "file"
    return f"unclassified_{stem}", "unknown", "manual_classification_required"


def discover_sources(
    config: PipelineConfig,
    logger: logging.Logger | None = None,
) -> tuple[list[SourceFileRecord], dict[str, object]]:
    """Scan configured source roots, compute checksums, and detect exact duplicates."""
    discovery_ts = _utc_iso()
    supported = set(config.supported_extensions)
    raw_entries: list[dict[str, object]] = []
    skipped_unsupported = 0
    skipped_excluded = 0
    security_rejections: list[dict[str, str]] = []

    def _record_rejection(p: Path, reason: str) -> None:
        try:
            rel_repr = p.relative_to(config.project_root).as_posix()
        except ValueError:
            rel_repr = str(p)
        security_rejections.append({"relative_path": rel_repr, "reason": reason})
        if logger:
            logger.warning("discovery_unsafe_path_rejected path=%s reason=%s", rel_repr, reason)

    for root in config.source_roots:
        if not root.exists() and not is_symlink_or_junction(root):
            if logger:
                logger.warning("source_root_missing path=%s", root)
            continue
        if is_symlink_or_junction(root):
            _record_rejection(root, "source_root_is_symlink_or_junction")
            continue

        candidate_files: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
            dp = Path(dirpath)
            safe_dirs: list[str] = []
            for dname in sorted(dirnames):
                sub_dir = dp / dname
                unsafe, reason = is_unsafe_source_path(sub_dir, root)
                if unsafe:
                    _record_rejection(sub_dir, reason)
                else:
                    safe_dirs.append(dname)
            dirnames[:] = safe_dirs

            for fname in sorted(filenames):
                fp = dp / fname
                unsafe, reason = is_unsafe_source_path(fp, root)
                if unsafe:
                    _record_rejection(fp, reason)
                else:
                    candidate_files.append(fp)

        for file_path in sorted(candidate_files):
            # Re-verify path containment immediately before reading to reduce TOCTOU risk
            unsafe, reason = is_unsafe_source_path(file_path, root)
            if unsafe:
                _record_rejection(file_path, reason)
                continue
            if not file_path.is_file():
                continue
            rel_path = file_path.relative_to(config.project_root).as_posix()
            if config.exclude_patterns and _matches_exclude_pattern(rel_path, config.exclude_patterns):
                skipped_excluded += 1
                if logger:
                    logger.info("skipped_excluded_file path=%s", rel_path)
                continue
            ext = file_path.suffix.lower()
            if ext not in supported:
                skipped_unsupported += 1
                if logger:
                    logger.info("skipped_unsupported_file path=%s ext=%s", file_path, ext)
                continue

            stat = file_path.stat()
            sha256 = compute_sha256_streaming(file_path, config.checksum_chunk_size_bytes)
            dataset_id, dataset_family, classification_status = classify_source_file(
                rel_path,
                config.classification_rules,
            )
            source_format = config.extension_to_format.get(ext, ext.lstrip(".").upper())
            raw_entries.append(
                {
                    "source_file_id": generate_source_file_id(rel_path),
                    "dataset_id": dataset_id,
                    "relative_path": rel_path,
                    "file_name": file_path.name,
                    "extension": ext,
                    "file_size_bytes": int(stat.st_size),
                    "modified_time": _utc_iso(stat.st_mtime),
                    "sha256": sha256,
                    "source_format": source_format,
                    "discovery_time": discovery_ts,
                    "classification_status": classification_status,
                    "ingestion_status": "discovered",
                    "dataset_family": dataset_family,
                }
            )

    sha_to_paths: dict[str, list[str]] = defaultdict(list)
    for entry in raw_entries:
        sha_to_paths[str(entry["sha256"])].append(str(entry["relative_path"]))

    duplicate_groups = {
        sha: sorted(paths)
        for sha, paths in sha_to_paths.items()
        if len(paths) > 1
    }

    records: list[SourceFileRecord] = []
    for entry in sorted(raw_entries, key=lambda item: str(item["relative_path"])):
        sha = str(entry["sha256"])
        is_dup = sha in duplicate_groups
        dup_group_id = f"dup_{sha[:12]}" if is_dup else ""
        records.append(
            SourceFileRecord(
                source_file_id=str(entry["source_file_id"]),
                dataset_id=str(entry["dataset_id"]),
                relative_path=str(entry["relative_path"]),
                file_name=str(entry["file_name"]),
                extension=str(entry["extension"]),
                file_size_bytes=int(entry["file_size_bytes"]),
                modified_time=str(entry["modified_time"]),
                sha256=sha,
                source_format=str(entry["source_format"]),
                discovery_time=str(entry["discovery_time"]),
                classification_status=str(entry["classification_status"]),
                ingestion_status=str(entry["ingestion_status"]),
                dataset_family=str(entry["dataset_family"]),
                is_duplicate_content=is_dup,
                duplicate_group_id=dup_group_id,
            )
        )

    family_counts: dict[str, int] = defaultdict(int)
    format_counts: dict[str, int] = defaultdict(int)
    unclassified_files: list[str] = []
    for rec in records:
        family_counts[rec.dataset_family] += 1
        format_counts[rec.source_format] += 1
        if rec.classification_status != "classified":
            unclassified_files.append(rec.relative_path)

    report: dict[str, object] = {
        "discovery_time": discovery_ts,
        "source_roots": [p.relative_to(config.project_root).as_posix() for p in config.source_roots if p.exists()],
        "total_files_discovered": len(records),
        "skipped_unsupported_files": skipped_unsupported,
        "skipped_excluded_files": skipped_excluded,
        "total_size_bytes": sum(r.file_size_bytes for r in records),
        "unique_checksums": len(sha_to_paths),
        "duplicate_content_groups_count": len(duplicate_groups),
        "duplicate_content_groups": [
            {
                "duplicate_group_id": f"dup_{sha[:12]}",
                "sha256": sha,
                "file_count": len(paths),
                "relative_paths": paths,
            }
            for sha, paths in sorted(duplicate_groups.items())
        ],
        "counts_by_family": dict(sorted(family_counts.items())),
        "counts_by_format": dict(sorted(format_counts.items())),
        "unclassified_count": len(unclassified_files),
        "unclassified_files": unclassified_files,
        "security_rejections_count": len(security_rejections),
        "security_rejections": security_rejections,
    }

    if logger:
        logger.info(
            "discovery_completed files=%d unique_checksums=%d duplicate_groups=%d unclassified=%d",
            len(records),
            len(sha_to_paths),
            len(duplicate_groups),
            len(unclassified_files),
        )

    return records, report


def write_discovery_outputs(
    config: PipelineConfig,
    records: list[SourceFileRecord],
    report: dict[str, object],
) -> None:
    """Write ``source_manifest.csv``, ``source_manifest.json``, and ``discovery_report.json``."""
    config.manifest_csv.parent.mkdir(parents=True, exist_ok=True)
    config.manifest_json.parent.mkdir(parents=True, exist_ok=True)
    config.discovery_report_json.parent.mkdir(parents=True, exist_ok=True)

    with config.manifest_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(MANIFEST_FIELDS))
        writer.writeheader()
        for rec in records:
            writer.writerow(asdict(rec))

    manifest_payload = {
        "generated_at": report.get("discovery_time"),
        "total_files": len(records),
        "files": [asdict(rec) for rec in records],
    }
    config.manifest_json.write_text(
        json.dumps(manifest_payload, indent=2),
        encoding="utf-8",
    )
    config.discovery_report_json.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
