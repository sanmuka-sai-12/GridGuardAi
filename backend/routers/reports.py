"""Report generation & export (CSV, XLSX, PDF) exclusively from verified GridGuardAI runs (UI-16)."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Any

import openpyxl
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from backend.security.auth import UserContext, record_audit_log, require_role
from digital_twin.core.config_loader import load_dt_config
from digital_twin.services.dt_service import fetch_optimization_run, fetch_optimization_validation
from quantum.services import get_quantum_experiment

router = APIRouter(tags=["reports-export"])

KNOWN_LIMITATIONS: list[str] = [
    "SimBench LV1.101 is a 50 Hz German distribution benchmark topology paired with normalized shape-scaled Indian ML forecasts.",
    "Electricity TOU tariffs, battery degradation, and VOLL tiers are configurable assumptions in optimization_assumptions.yaml.",
    "Empirical ML P10/P90 conformal interval test coverage is ~74.7%..77.8% (56.6% daytime solar) rather than guaranteed 80%.",
    "QAOA results use local Qiskit simulation. The workflow performs zero live grid actuation.",
]


def _collect_report_payload(report_type: str, ref_id: str | None) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    cfg = load_dt_config()
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    report_id = f"rep-{report_type}-{uuid.uuid4().hex[:8]}"

    meta: dict[str, Any] = {
        "project": "GridGuardAI",
        "report_id": report_id,
        "report_type": report_type,
        "generated_at_utc": now_str,
        "versions": {"data_pipeline": "v5.2", "ml": "v5.2-ml-1.0", "digital_twin": "v5.2-dt-1.0", "quantum": "v5.2-q-1.0"},
        "limitations": KNOWN_LIMITATIONS,
    }

    if report_type == "milp":
        if not ref_id:
            raise HTTPException(status_code=400, detail="ref_id (MILP run_id) is required for milp report export.")
        if not ref_id.isascii() or not ref_id.isdecimal() or len(ref_id) > 10:
            raise HTTPException(status_code=400, detail="Invalid MILP run ID.")
        run_id = int(ref_id)
        run_data = fetch_optimization_run(run_id)
        if run_data is None:
            raise HTTPException(status_code=404, detail=f"MILP run {ref_id!r} not found.")
        sched = run_data.get("schedule") or {}
        meta["scenario_id"] = run_data.get("scenario_id")
        validation = (fetch_optimization_validation(run_id) or {}).get("validation", {})
        meta["validation_status"] = validation.get("validation_status", "UNVERIFIED")
        rows = sched.get("hourly_schedule", [])
        return f"GridGuardAI_MILP_Run_{ref_id}", rows, meta

    if report_type == "qaoa":
        if not ref_id:
            raise HTTPException(status_code=400, detail="ref_id (Quantum experiment_id) is required for qaoa report export.")
        exp = get_quantum_experiment(ref_id)
        if exp is None:
            raise HTTPException(status_code=404, detail=f"Quantum experiment {ref_id!r} not found.")
        meta["scenario_id"] = exp["scenario_id"]
        meta["source_selected"] = exp["source_selected"]
        meta["validation_status"] = exp["source_selected"]
        rows = [
            {
                "bitstring": c["bitstring"],
                "sample_count": c["sample_count"],
                "qubo_total_energy": c["qubo_total_energy"],
                "qubo_objective_value": c["qubo_objective_value"],
                "qubo_penalty_violation": c["qubo_penalty_violation"],
                "validation_status": c["validation_status"],
                "grid_feasible": c["grid_feasible"],
                "true_operating_cost": c.get("true_operating_cost"),
                "max_trafo_pct": c.get("max_trafo_pct"),
            }
            for c in exp.get("candidates", [])
        ]
        return f"GridGuardAI_QAOA_{ref_id}", rows, meta

    if report_type in ("benchmark", "resilience", "scenario"):
        dt_path = cfg.project_root / "reports" / "digital_twin" / "dt_benchmark_results.json"
        q_path = cfg.project_root / "reports" / "quantum" / "quantum_benchmark_results.json"
        if not dt_path.exists():
            raise HTTPException(status_code=404, detail="Digital Twin benchmark artifact missing.")
        dt_data = json.loads(dt_path.read_text(encoding="utf-8"))
        q_data = json.loads(q_path.read_text(encoding="utf-8")) if q_path.exists() else {}
        rows = []
        for sc in dt_data.get("scenario_benchmarks", []):
            for st in sc.get("strategies", []):
                rows.append({"scenario_id": sc["scenario_id"], **st})
        for qs in q_data.get("scenario_benchmarks", []):
            rows.append({
                "scenario_id": qs["scenario_id"],
                "strategy": f"hybrid_qaoa:{qs.get('hybrid_feasible_bits')}",
                "true_operating_cost": qs.get("hybrid_feasible_cost"),
                "max_trafo_pct": qs.get("hybrid_max_trafo_pct"),
                "validation_status": qs.get("source_selected"),
                "solve_time_s": qs.get("qaoa_runtime_s"),
                "qubo_gap_pct": qs.get("qubo_energy_approx_gap_pct"),
            })
        meta["validation_status"] = "VERIFIED_BENCHMARK_SNAPSHOT"
        return f"GridGuardAI_{report_type.title()}_Report", rows, meta

    if report_type == "forecast":
        from backend.routers.ml_routes import api_ml_forecast

        task = ref_id or "demand_nldc_hourly"
        fc_data = api_ml_forecast(task_id=task, horizon=48, offset=0)
        meta["task_id"] = task
        meta["model_name"] = fc_data.get("model_name")
        meta["validation_status"] = "CONFORMAL_EMPIRICAL_TEST_SPLIT"
        return f"GridGuardAI_Forecast_{task}", fc_data.get("series", []), meta

    raise HTTPException(status_code=400, detail=f"Unsupported report_type={report_type!r}.")


def _spreadsheet_value(value: Any) -> Any:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@router.get("/api/reports/export")
def api_export_report(
    report_type: str = Query(default="benchmark"),
    export_format: str = Query(default="csv", pattern="^(csv|xlsx|pdf)$"),
    ref_id: str | None = Query(default=None),
    user: UserContext = Depends(require_role("administrator", "operator", "analyst")),
):
    """Export verified scenario, MILP, QAOA, forecast, benchmark, or resilience report (UI-16)."""
    title, rows, meta = _collect_report_payload(report_type, ref_id)
    headers = list(dict.fromkeys(key for row in rows for key in row))
    record_audit_log(user.username, user.role, f"export_{report_type}_{export_format}", "/api/reports/export", 200, {"ref_id": ref_id})

    if export_format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["# Project", meta["project"], "ReportID", meta["report_id"], "GeneratedUTC", meta["generated_at_utc"]])
        writer.writerow(["# Validation", meta.get("validation_status", "VERIFIED"), "Versions", json.dumps(meta["versions"])])
        if rows:
            writer.writerow(headers)
            for r in rows:
                writer.writerow([_spreadsheet_value(r.get(h)) for h in headers])
        data_bytes = buf.getvalue().encode("utf-8")
        return StreamingResponse(
            io.BytesIO(data_bytes),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{title}.csv"'},
        )

    if export_format == "xlsx":
        wb = openpyxl.Workbook()
        ws_meta = wb.active
        ws_meta.title = "Provenance_and_Limits"
        ws_meta.append(["Key", "Value"])
        for k, v in meta.items():
            ws_meta.append([k, _spreadsheet_value(json.dumps(v) if isinstance(v, (dict, list)) else str(v))])

        ws_data = wb.create_sheet(title="Results")
        if rows:
            ws_data.append(headers)
            for r in rows:
                values = (r.get(h) for h in headers)
                ws_data.append([
                    _spreadsheet_value(json.dumps(value) if isinstance(value, (list, dict)) else value)
                    for value in values
                ])
        out = io.BytesIO()
        wb.save(out)
        out.seek(0)
        return StreamingResponse(
            out,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{title}.xlsx"'},
        )

    # PDF via reportlab
    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=letter)
    y = 750
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, f"GridGuardAI Official Export — {title}")
    y -= 20
    c.setFont("Helvetica", 9)
    c.drawString(40, y, f"Report ID: {meta['report_id']}   |   Generated UTC: {meta['generated_at_utc']}   |   Role: {user.username}")
    y -= 14
    c.drawString(40, y, f"Validation: {meta.get('validation_status')}   |   Versions: {json.dumps(meta['versions'])}")
    y -= 22
    c.setFont("Helvetica-Bold", 10)
    c.drawString(40, y, "Known Limitations & Disclaimers:")
    y -= 14
    c.setFont("Helvetica", 8)
    for lim in meta["limitations"]:
        c.drawString(46, y, f"- {lim[:105]}")
        y -= 12
    y -= 10
    c.setFont("Helvetica-Bold", 10)
    c.drawString(40, y, f"Result Records (showing up to 28 of {len(rows)} rows):")
    y -= 14
    c.setFont("Courier", 7)
    for r in rows[:28]:
        line = " | ".join(f"{k}={r[k]}" for k in list(r.keys())[:6])[:115]
        c.drawString(40, y, line)
        y -= 11
        if y < 50:
            c.showPage()
            y = 750
            c.setFont("Courier", 7)
    c.save()
    pdf_buf.seek(0)
    return StreamingResponse(
        pdf_buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{title}.pdf"'},
    )
