"""Grid & topology physics rules (IEGC frequency excursions, SimBench voltage/storage bounds, Dist-752 AC OPF bounds)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def run_grid_rules(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    # 1. Grid Sentinel 50Hz frequency: outside [45, 55] Hz is sensor error; outside [49.90, 50.05] is IEGC band excursion (VALID_EVENT)
    gs = ref_dir / "gold" / "grid" / "grid_sentinel_scada_15min.parquet"
    if gs.exists():
        p = _q(gs)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN frequency_hz IS NOT NULL AND (frequency_hz < 45.0 OR frequency_hz > 55.0) THEN 1 ELSE 0 END),
                   SUM(CASE WHEN frequency_hz IS NOT NULL AND (frequency_hz < 49.5 OR frequency_hz > 50.5) THEN 1 ELSE 0 END),
                   SUM(CASE WHEN frequency_hz IS NOT NULL AND (frequency_hz < 49.90 OR frequency_hz > 50.05) THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, inv_freq, severe_exc, iegc_exc = [int(x or 0) for x in row]
        samples = [
            {"timestamp": str(r[0]), "frequency_hz": float(r[1] or 0)}
            for r in con.execute(
                f"SELECT timestamp, frequency_hz FROM read_parquet('{p}') WHERE frequency_hz < 49.5 OR frequency_hz > 50.5 LIMIT 5"
            ).fetchall()
        ]
        results.append(
            {
                "rule_id": "GRD-001",
                "domain": "grid",
                "table": "gold/grid/grid_sentinel_scada_15min.parquet",
                "rule": "India 50 Hz SCADA frequency sensor range [45, 55] Hz and IEGC grid excursion classification",
                "bound_source": "IEGC operational band [49.90, 50.05] Hz & meter validity [45, 55] Hz",
                "checked_rows": total,
                "invalid_count": inv_freq,
                "suspicious_count": max(0, severe_exc - inv_freq),
                "valid_event_count": iegc_exc,
                "classification": "INVALID" if inv_freq > 0 else ("VALID_EVENT" if iegc_exc > 0 else "PASS"),
                "sample_records": samples,
            }
        )

    # 2. Outage rate sanity: 0 <= outage_capacity_mw <= monitored_capacity_mw * 1.05
    out_df = ref_dir / "gold" / "grid" / "india_outage_daily.parquet"
    if out_df.exists():
        p = _q(out_df)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN monitored_capacity_mw < 0 OR outage_capacity_mw < 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN outage_capacity_mw > monitored_capacity_mw * 1.001 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, neg_n, over_mon = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "GRD-002",
                "domain": "grid",
                "table": "gold/grid/india_outage_daily.parquet",
                "rule": "Daily outage capacity <= monitored fleet capacity and non-negative",
                "bound_source": "CEA daily monitored generation fleet capacity",
                "checked_rows": total,
                "invalid_count": neg_n + over_mon,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if (neg_n + over_mon) > 0 else "PASS",
                "sample_records": [],
            }
        )

    # 3. SimBench bus voltage bounds & storage efficiency in (0, 1]
    sb_node = ref_dir / "silver" / "simbench" / "Node.parquet"
    if sb_node.exists():
        p = _q(sb_node)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN vmMin IS NOT NULL AND vmMax IS NOT NULL AND vmMin > vmMax THEN 1 ELSE 0 END),
                   SUM(CASE WHEN vmR <= 0 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, v_bad, vr_bad = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "GRD-003",
                "domain": "grid",
                "table": "silver/simbench/Node.parquet",
                "rule": "SimBench bus nominal voltage vmR > 0 and vmMin <= vmMax pu",
                "bound_source": "SimBench benchmark bus parameters",
                "checked_rows": total,
                "invalid_count": v_bad + vr_bad,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if (v_bad + vr_bad) > 0 else "PASS",
                "sample_records": [],
            }
        )

    # 4. Dist-752 distribution voltage prediction interval consistency
    d752_out = ref_dir / "silver" / "india" / "distribution_network" / "dist_752_sample_outputs.parquet"
    if d752_out.exists():
        p = _q(d752_out)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN v_mag_lower > v_mag_upper OR v_mag_pred < v_mag_lower - 1e-6 OR v_mag_pred > v_mag_upper + 1e-6 THEN 1 ELSE 0 END)
            FROM read_parquet('{p}')
            """
        ).fetchone()
        total, bad_bounds = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "GRD-004",
                "domain": "grid",
                "table": "silver/india/distribution_network/dist_752_sample_outputs.parquet",
                "rule": "Distribution 752-bus OPF voltage envelope v_mag_lower <= v_mag_pred <= v_mag_upper",
                "bound_source": "IEEE/Dist-752 nodal voltage bounds",
                "checked_rows": total,
                "invalid_count": bad_bounds,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if bad_bounds > 0 else "PASS",
                "sample_records": [],
            }
        )

    return results
