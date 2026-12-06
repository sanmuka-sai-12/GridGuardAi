"""Unified Cross-Layer Data Reconciliation Engine (Improvement 5)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from data_platform.config import PipelineConfig
from data_platform.reconciliation.asset_reconciliation import reconcile_assets
from data_platform.reconciliation.energy_reconciliation import reconcile_energy_integrals
from data_platform.reconciliation.row_reconciliation import reconcile_row_counts
from data_platform.reconciliation.timestamp_reconciliation import reconcile_timestamps_and_timezones
from data_platform.reconciliation.unit_reconciliation import reconcile_unit_conversions


def run_cross_layer_reconciliation(
    cfg: PipelineConfig,
    *,
    reference_version: str = "v5.1",
    report_dir: Path | None = None,
) -> dict[str, Any]:
    """Run row, energy-integral, timestamp/tz, unit, and asset reconciliations across all layers."""
    project_root = cfg.project_root
    ref_dir = project_root / "data" / "versions" / reference_version
    out_dir = report_dir or (project_root / "reports" / "release_a")
    out_dir.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    con = duckdb.connect()
    try:
        checks: list[dict[str, Any]] = []
        checks.extend(reconcile_row_counts(project_root, reference_version=reference_version))
        checks.extend(reconcile_energy_integrals(con, ref_dir))
        checks.extend(reconcile_timestamps_and_timezones(con, ref_dir))
        checks.extend(reconcile_unit_conversions(con, ref_dir))
        checks.extend(reconcile_assets(con, ref_dir))
    finally:
        con.close()

    # Include legacy milestone 8 reconciliation summary for continuity
    v51_rec_path = ref_dir / "quality_reports" / "reconciliation_report.json"
    legacy_summary = {}
    if v51_rec_path.exists():
        v51_rec = json.loads(v51_rec_path.read_text(encoding="utf-8"))
        legacy_summary = {
            "total_checks": v51_rec.get("total_checks"),
            "passed": v51_rec.get("passed"),
            "failed": v51_rec.get("failed"),
        }

    pass_n = sum(1 for c in checks if c["status"] == "PASS")
    warn_n = sum(1 for c in checks if c["status"] == "WARNING")
    fail_n = sum(1 for c in checks if c["status"] == "FAIL")
    overall = "FAIL" if fail_n > 0 else ("WARNING" if warn_n > 0 else "PASS")

    report = {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "overall_status": overall,
        "total_checks": len(checks),
        "counts": {"PASS": pass_n, "WARNING": warn_n, "FAIL": fail_n},
        "v5_1_milestone8_reference": legacy_summary,
        "checks": checks,
    }

    (out_dir / "cross_layer_energy_reconciliation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_lines = [
        "# Cross-Layer Energy Reconciliation Report (Release A — Improvement 5)",
        "",
        f"- **Generated:** `{now_iso}`",
        f"- **Reference Version:** `{reference_version}`",
        f"- **Overall Status:** **{overall}** (`PASS={pass_n}`, `WARNING={warn_n}`, `FAIL={fail_n}`)",
        "",
        "| Check ID | Scope | Metric | Status |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for c in checks:
        md_lines.append(f"| `{c['check_id']}` | `{c['scope']}` | {c['metric']} | **{c['status']}** |")
    (out_dir / "cross_layer_energy_reconciliation_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report
