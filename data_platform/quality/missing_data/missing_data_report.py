"""Missing-Data Intelligence orchestrator, report generator, and PostgreSQL sync (Improvement 4)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from data_platform.config import PipelineConfig
from data_platform.db.release_a_sync import sync_missing_data_events_pg
from data_platform.quality.missing_data.gap_analyzer import analyze_temporal_gaps
from data_platform.quality.missing_data.imputation_policy import (
    resolve_imputation_policy,
    validate_no_silent_zero_fill_in_report,
)
from data_platform.quality.missing_data.missing_classifier import classify_missing_finding
from data_platform.quality.missing_data.missing_detector import detect_missing_signals


def run_missing_data_intelligence(
    cfg: PipelineConfig,
    *,
    reference_version: str = "v5.1",
    report_dir: Path | None = None,
    sync_postgres: bool = False,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Detect, classify, gap-analyze, enforce policies, report, and sync missing-data intelligence."""
    project_root = cfg.project_root
    ref_dir = project_root / "data" / "versions" / reference_version
    out_dir = report_dir or (project_root / "reports" / "release_a")
    out_dir.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    con = duckdb.connect()
    try:
        raw_findings = detect_missing_signals(con, ref_dir)
        gaps = analyze_temporal_gaps(con, ref_dir)
    finally:
        con.close()

    classified_events: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {}
    pg_rows: list[dict[str, Any]] = []
    for f in raw_findings:
        cat = classify_missing_finding(f)
        policy = resolve_imputation_policy(cat)
        category_counts[cat] = category_counts.get(cat, 0) + 1
        evt_id = hashlib.sha256(
            f"{f['layer']}|{f['table_name']}|{f['column_name']}|{f['signal_type']}".encode("utf-8")
        ).hexdigest()[:32]
        rec = {
            **f,
            "event_id": evt_id,
            "missing_category": cat,
            "imputation_policy": policy,
            "recorded_at": now_iso,
        }
        classified_events.append(rec)
        pg_rows.append(
            {
                "event_id": evt_id,
                "layer": str(f["layer"])[:32],
                "table_name": str(f["table_name"])[:160],
                "column_name": str(f["column_name"])[:160],
                "missing_category": cat[:64],
                "missing_count": int(f["missing_count"]),
                "total_rows": int(f["total_rows"]),
                "missing_pct": float(f["missing_pct"]),
                "imputation_policy": policy[:64],
                "window_start": str(f["window_start"])[:64],
                "window_end": str(f["window_end"])[:64],
                "details_json": {"signal_type": f["signal_type"]},
                "recorded_at": now_iso,
            }
        )

    policy_audit = validate_no_silent_zero_fill_in_report(classified_events)
    pg_res = None
    if sync_postgres:
        pg_res = sync_missing_data_events_pg(pg_rows, database_url=database_url, required=False)

    report = {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "status": "PASS" if policy_audit["all_protected_from_silent_zero_fill"] else "FAIL",
        "total_missing_signals": len(classified_events),
        "category_counts": category_counts,
        "temporal_gaps": gaps,
        "policy_audit": policy_audit,
        "events": classified_events,
        "postgres_sync": pg_res,
    }

    (out_dir / "missing_data_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_lines = [
        "# Intelligent Missing-Data Report (Release A — Improvement 4)",
        "",
        f"- **Generated:** `{now_iso}`",
        f"- **Reference Version:** `{reference_version}`",
        f"- **Status:** **{report['status']}** (`{len(classified_events)}` missing signals classified, `{policy_audit['protected_outage_and_structural_events']}` outage/structural signals protected against silent zero-fill)",
        "",
        "## Temporal Continuity Summary",
        "| Table | Timestamp Col | Cadence (s) | Gap Events | Max Gap (h) | Status |",
        "| :--- | :--- | ---: | ---: | ---: | :--- |",
    ]
    for g in gaps:
        md_lines.append(
            f"| `{g['table_name']}` | `{g['timestamp_column']}` | {g['expected_cadence_seconds']} | {g['gap_events_count']} | {g['max_gap_hours']} | **{g['continuity_status']}** |"
        )
    md_lines.extend(
        [
            "",
            "## Classified Missing & Outage Signals (Top 25 by Missing %)",
            "| Layer | Table | Column / Signal | Category | Missing % | Count | Policy |",
            "| :--- | :--- | :--- | :--- | ---: | ---: | :--- |",
        ]
    )
    for e in sorted(classified_events, key=lambda x: x["missing_pct"], reverse=True)[:25]:
        md_lines.append(
            f"| `{e['layer']}` | `{e['table_name']}` | `{e['column_name']}` | `{e['missing_category']}` | {e['missing_pct']:.2f}% | {e['missing_count']:,} | `{e['imputation_policy']}` |"
        )
    (out_dir / "missing_data_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report
