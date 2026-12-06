"""Cross-layer energy integral reconciliation: E = sum(P * dt)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def reconcile_energy_integrals(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    """Verify energy integrals E = sum(P * dt) across Silver, Gold, and cross-source tables."""
    checks: list[dict[str, Any]] = []

    # 1. CEEW Smart Meter Interval (21.39M rows) total kWh vs Gold ceew_hourly total_energy_kwh
    ceew_sil = ref_dir / "silver" / "india" / "smart_meter" / "ceew_smart_meter_interval.parquet"
    ceew_hr = ref_dir / "gold" / "smart_meter" / "ceew_hourly.parquet"
    ceew_15 = ref_dir / "gold" / "smart_meter" / "ceew_15min.parquet"
    if ceew_sil.exists() and ceew_hr.exists() and ceew_15.exists():
        e_sil = float(con.execute(f"SELECT SUM(COALESCE(energy_kwh, 0)) FROM read_parquet('{_q(ceew_sil)}')").fetchone()[0] or 0)
        e_hr = float(con.execute(f"SELECT SUM(COALESCE(total_energy_kwh, 0)) FROM read_parquet('{_q(ceew_hr)}')").fetchone()[0] or 0)
        e_15 = float(con.execute(f"SELECT SUM(COALESCE(total_energy_kwh, 0)) FROM read_parquet('{_q(ceew_15)}')").fetchone()[0] or 0)
        rel_diff_hr = abs(e_sil - e_hr) / max(e_sil, 1.0) * 100.0
        rel_diff_15 = abs(e_sil - e_15) / max(e_sil, 1.0) * 100.0
        checks.append(
            {
                "check_id": "REC-ENG-001",
                "scope": "ceew_silver_to_gold_15min_and_hourly",
                "metric": f"silver_kwh={e_sil:,.2f}, gold_15m_kwh={e_15:,.2f} (diff={rel_diff_15:.4f}%), gold_hr_kwh={e_hr:,.2f} (diff={rel_diff_hr:.4f}%)",
                "status": "PASS" if (rel_diff_hr < 0.05 and rel_diff_15 < 0.05) else "WARNING",
            }
        )

    # 2. Godishala 33/11kV substation Silver power_kw * 1h vs Gold power_kw * 1h
    godi_sil = ref_dir / "silver" / "india" / "substation_load" / "godishala_33_11kv_hourly.parquet"
    godi_gld = ref_dir / "gold" / "substation" / "godishala_substation_hourly.parquet"
    if godi_sil.exists() and godi_gld.exists():
        e_gs = float(con.execute(f"SELECT SUM(COALESCE(power_kw, 0)) / 1000.0 FROM read_parquet('{_q(godi_sil)}')").fetchone()[0] or 0)
        e_gg = float(con.execute(f"SELECT SUM(COALESCE(power_kw, 0)) / 1000.0 FROM read_parquet('{_q(godi_gld)}')").fetchone()[0] or 0)
        diff = abs(e_gs - e_gg)
        checks.append(
            {
                "check_id": "REC-ENG-002",
                "scope": "godishala_silver_to_gold_mwh",
                "metric": f"silver_mwh={e_gs:,.2f}, gold_mwh={e_gg:,.2f}, abs_diff={diff:.4f}",
                "status": "PASS" if diff < 0.01 else "FAIL",
            }
        )

    # 3. NLDC hourly Gold demand vs renewable observation solar/wind energy (dt = 1.0h)
    dem_hr = ref_dir / "gold" / "demand" / "india_demand_hourly.parquet"
    ren_hr = ref_dir / "gold" / "renewable" / "india_renewable_observations_hourly.parquet"
    if dem_hr.exists() and ren_hr.exists():
        sol_d, wnd_d = con.execute(
            f"SELECT SUM(COALESCE(solar_mw,0))/1000.0, SUM(COALESCE(wind_mw,0))/1000.0 FROM read_parquet('{_q(dem_hr)}')"
        ).fetchone()
        sol_r, wnd_r = con.execute(
            f"SELECT SUM(COALESCE(solar_mw,0))/1000.0, SUM(COALESCE(wind_mw,0))/1000.0 FROM read_parquet('{_q(ren_hr)}')"
        ).fetchone()
        diff_sol = abs(float(sol_d or 0) - float(sol_r or 0))
        diff_wnd = abs(float(wnd_d or 0) - float(wnd_r or 0))
        checks.append(
            {
                "check_id": "REC-ENG-003",
                "scope": "nldc_demand_vs_renewable_gold_mu",
                "metric": f"solar_mu_diff={diff_sol:.4f}, wind_mu_diff={diff_wnd:.4f}",
                "status": "PASS" if (diff_sol < 0.1 and diff_wnd < 0.1) else "FAIL",
            }
        )

    # 4. Grid Sentinel 15-min integral (P_MW * 0.25h / 1000 = MU) vs Silver SCADA clean integral
    gs_sil = ref_dir / "silver" / "india" / "grid_sentinel" / "grid_sentinel_scada_clean.parquet"
    gs_gld = ref_dir / "gold" / "grid" / "grid_sentinel_scada_15min.parquet"
    if gs_sil.exists() and gs_gld.exists():
        mu_s = float(con.execute(f"SELECT SUM(COALESCE(demand_met_mw,0))*0.25/1000.0 FROM read_parquet('{_q(gs_sil)}')").fetchone()[0] or 0)
        mu_g = float(con.execute(f"SELECT SUM(COALESCE(demand_met_mw,0))*0.25/1000.0 FROM read_parquet('{_q(gs_gld)}')").fetchone()[0] or 0)
        checks.append(
            {
                "check_id": "REC-ENG-004",
                "scope": "grid_sentinel_15min_integral_mu",
                "metric": f"silver_mu={mu_s:,.2f}, gold_mu={mu_g:,.2f}, diff={abs(mu_s - mu_g):.4f}",
                "status": "PASS" if abs(mu_s - mu_g) < 0.01 else "FAIL",
            }
        )

    # 5. POSOCO vs Grid Sentinel Gold reconciliation summary pass rate
    pgs = ref_dir / "gold" / "renewable" / "posoco_grid_sentinel_reconciliation.parquet"
    if pgs.exists():
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   MEDIAN(ABS(COALESCE(rel_diff_pct, 0))),
                   SUM(CASE WHEN ABS(COALESCE(rel_diff_pct, 0)) <= 10.0 THEN 1 ELSE 0 END)
            FROM read_parquet('{_q(pgs)}')
            """
        ).fetchone()
        cnt, med_pct, within_10 = int(row[0] or 0), float(row[1] or 0.0), int(row[2] or 0)
        checks.append(
            {
                "check_id": "REC-ENG-005",
                "scope": "posoco_vs_grid_sentinel_overlap",
                "metric": f"pairs={cnt}, median_abs_rel_diff_pct={med_pct:.3f}%, within_10pct={within_10}/{cnt}",
                "status": "PASS" if (cnt > 0 and med_pct < 5.0) else "WARNING",
            }
        )

    return checks
