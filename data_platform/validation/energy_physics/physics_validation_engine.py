"""Unified Energy-Specific Physics Validation Engine (Improvement 3)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from data_platform.config import PipelineConfig
from data_platform.validation.energy_physics.battery_rules import run_battery_rules
from data_platform.validation.energy_physics.demand_rules import run_demand_rules
from data_platform.validation.energy_physics.diesel_rules import run_diesel_rules
from data_platform.validation.energy_physics.grid_rules import run_grid_rules
from data_platform.validation.energy_physics.power_balance_rules import run_power_balance_rules
from data_platform.validation.energy_physics.solar_rules import run_solar_rules
from data_platform.validation.energy_physics.weather_rules import run_weather_rules
from data_platform.validation.energy_physics.wind_rules import run_wind_rules


def run_energy_physics_validation(
    cfg: PipelineConfig,
    *,
    reference_version: str = "v5.1",
    report_dir: Path | None = None,
) -> dict[str, Any]:
    """Run all 8 energy-physics rule suites against the reference version without altering frozen files."""
    project_root = cfg.project_root
    ref_dir = project_root / "data" / "versions" / reference_version
    cfg_dir = cfg.quality_rules_dir.parent
    out_dir = report_dir or (project_root / "reports" / "release_a")
    out_dir.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    con = duckdb.connect()
    try:
        rules: list[dict[str, Any]] = []
        rules.extend(run_demand_rules(con, ref_dir))
        rules.extend(run_solar_rules(con, ref_dir))
        rules.extend(run_wind_rules(con, ref_dir))
        rules.extend(run_battery_rules(con, ref_dir))
        rules.extend(run_diesel_rules(con, ref_dir))
        rules.extend(run_weather_rules(con, ref_dir, cfg_dir=cfg_dir))
        rules.extend(run_grid_rules(con, ref_dir))
        rules.extend(run_power_balance_rules(con, ref_dir))
    finally:
        con.close()

    total_rules = len(rules)
    counts_by_class = {
        "PASS": sum(1 for r in rules if r["classification"] == "PASS"),
        "VALID_EVENT": sum(1 for r in rules if r["classification"] == "VALID_EVENT"),
        "SUSPICIOUS": sum(1 for r in rules if r["classification"] == "SUSPICIOUS"),
        "INVALID": sum(1 for r in rules if r["classification"] == "INVALID"),
    }
    total_invalid = sum(int(r.get("invalid_count", 0)) for r in rules)
    total_suspicious = sum(int(r.get("suspicious_count", 0)) for r in rules)
    total_valid_events = sum(int(r.get("valid_event_count", 0)) for r in rules)

    overall_status = "FAIL" if counts_by_class["INVALID"] > 0 else ("WARNING" if counts_by_class["SUSPICIOUS"] > 0 else "PASS")
    report = {
        "generated_at": now_iso,
        "reference_version": reference_version,
        "overall_status": overall_status,
        "total_rules_executed": total_rules,
        "classification_counts": counts_by_class,
        "total_invalid_rows": total_invalid,
        "total_suspicious_rows": total_suspicious,
        "total_valid_event_rows": total_valid_events,
        "rules": rules,
    }

    json_path = out_dir / "energy_physics_validation_report.json"
    md_path = out_dir / "energy_physics_validation_report.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# Energy Physics Validation Report (Release A — Improvement 3)",
        "",
        f"- **Generated:** `{now_iso}`",
        f"- **Reference Version:** `{reference_version}`",
        f"- **Overall Status:** **{overall_status}**",
        f"- **Rules Executed:** `{total_rules}` (`PASS={counts_by_class['PASS']}`, `VALID_EVENT={counts_by_class['VALID_EVENT']}`, `SUSPICIOUS={counts_by_class['SUSPICIOUS']}`, `INVALID={counts_by_class['INVALID']}`)",
        "",
        "| Rule ID | Domain | Table | Classification | Checked Rows | Invalid | Suspicious | Valid Events | Bound Source |",
        "| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- |",
    ]
    for r in rules:
        md_lines.append(
            f"| `{r['rule_id']}` | `{r['domain']}` | `{r['table']}` | **{r['classification']}** | {r['checked_rows']:,} | {r['invalid_count']:,} | {r['suspicious_count']:,} | {r['valid_event_count']:,} | {r['bound_source']} |"
        )
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    return report
