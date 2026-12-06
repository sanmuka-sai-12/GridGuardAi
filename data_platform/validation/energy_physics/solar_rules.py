"""Solar physics & consistency validation rules SOL-001..SOL-006 (v5.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import pyarrow.parquet as pq

from data_platform.validation.energy_physics.solar_root_cause_analyzer import (
    compute_india_max_solar_elevation_deg,
)


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def run_solar_rules(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    ren_obs = ref_dir / "gold" / "renewable" / "india_renewable_observations_hourly.parquet"
    dem_hr = ref_dir / "gold" / "demand" / "india_demand_hourly.parquet"
    re_cap = ref_dir / "silver" / "india" / "generation_external" / "state_installed_re_capacity_oct2022.parquet"

    installed_solar_cap_mw = None
    if re_cap.exists():
        cap_val = con.execute(
            f"SELECT SUM(COALESCE(solar_mw, 0)) FROM read_parquet('{_q(re_cap)}') "
            f"WHERE UPPER(TRIM(COALESCE(state_raw,''))) NOT LIKE '%ALL INDIA%' "
            f"AND UPPER(TRIM(COALESCE(state_raw,''))) NOT LIKE '%TOTAL%'"
        ).fetchone()[0]
        if cap_val and float(cap_val) > 0:
            installed_solar_cap_mw = float(cap_val)

    if ren_obs.exists():
        p = _q(ren_obs)
        obs_df = pq.read_table(ren_obs, columns=["timestamp_hour", "solar_mw", "solar_raw_mw", "astronomic_night_flag", "solar_quality_flag"]).to_pandas()
        total = len(obs_df)
        elev = compute_india_max_solar_elevation_deg(obs_df["timestamp_hour"])
        night_verified = elev <= 0.0
        sol_val = pd.to_numeric(obs_df["solar_mw"], errors="coerce")
        astro_flag = obs_df["astronomic_night_flag"].fillna(False).astype(bool).to_numpy()

        # SOL-001: Positive solar during verified astronomical night (max India solar elevation <= 0 deg)
        sol001_mask = night_verified & (sol_val > 0.0).to_numpy()
        sol001_cnt = int(sol001_mask.sum())
        samples_001 = [
            {
                "timestamp_hour": str(obs_df.loc[idx, "timestamp_hour"]),
                "solar_mw": float(sol_val.iloc[idx]),
                "max_elev_deg": float(elev[idx]),
                "flag": str(obs_df.loc[idx, "solar_quality_flag"]),
            }
            for idx in obs_df.index[sol001_mask][:5]
        ]
        results.append(
            {
                "rule_id": "SOL-001",
                "domain": "solar",
                "table": "gold/renewable/india_renewable_observations_hourly.parquet",
                "rule": "No positive solar generation during verified India astronomical night (max solar elevation <= 0 deg)",
                "bound_source": "7-point India NOAA astronomical elevation model (68.7E..97.0E, 8.1N..28.6N)",
                "checked_rows": total,
                "invalid_count": sol001_cnt,
                "suspicious_count": 0,
                "valid_event_count": int((night_verified & (sol_val == 0.0).to_numpy()).sum()),
                "classification": "INVALID" if sol001_cnt > 0 else "PASS",
                "sample_records": samples_001,
            }
        )

        # SOL-002: Solar generation exceeds MNRE installed capacity cap (with 1.35x grid/expansion margin)
        cap_lim = installed_solar_cap_mw * 1.35 if installed_solar_cap_mw else 100000.0
        over_cap = int((sol_val > cap_lim).sum())
        results.append(
            {
                "rule_id": "SOL-002",
                "domain": "solar",
                "table": "gold/renewable/india_renewable_observations_hourly.parquet",
                "rule": f"Solar generation <= {cap_lim:,.1f} MW capacity envelope",
                "bound_source": f"MNRE Oct-2022 state capacity ({installed_solar_cap_mw:.1f} MW * 1.35)" if installed_solar_cap_mw else "Configured upper capacity envelope",
                "checked_rows": total,
                "invalid_count": over_cap,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if over_cap > 0 else "PASS",
                "sample_records": [],
            }
        )

        # SOL-003: Negative solar generation (< 0 MW)
        neg_obs = int((sol_val < 0.0).sum())
        results.append(
            {
                "rule_id": "SOL-003",
                "domain": "solar",
                "table": "gold/renewable/india_renewable_observations_hourly.parquet",
                "rule": "Non-negative solar generation (solar_mw >= 0 MW)",
                "bound_source": "Physical non-negativity of PV inverter output",
                "checked_rows": total,
                "invalid_count": neg_obs,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if neg_obs > 0 else "PASS",
                "sample_records": [],
            }
        )

        # SOL-004: Timestamp monotonicity, uniqueness, and IST continuity mismatches
        ts_s = pd.to_datetime(obs_df["timestamp_hour"], errors="coerce")
        null_or_dup_ts = int(ts_s.isna().sum() + ts_s.duplicated().sum())
        non_mono = int((ts_s.diff().dt.total_seconds().dropna() <= 0).sum())
        results.append(
            {
                "rule_id": "SOL-004",
                "domain": "solar",
                "table": "gold/renewable/india_renewable_observations_hourly.parquet",
                "rule": "Solar timestamp non-null, unique, and strictly monotonically increasing (IST)",
                "bound_source": "Canonical hourly IST time-series index invariant",
                "checked_rows": total,
                "invalid_count": null_or_dup_ts + non_mono,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if (null_or_dup_ts + non_mono) > 0 else "PASS",
                "sample_records": [],
            }
        )

        # SOL-005: Solar unit & cross-table parity vs india_demand_hourly
        if dem_hr.exists():
            mismatch = int(
                con.execute(
                    f"""
                    SELECT COUNT(*)
                    FROM read_parquet('{p}') r
                    FULL OUTER JOIN read_parquet('{_q(dem_hr)}') d ON r.timestamp_hour = d.timestamp_hour
                    WHERE ABS(COALESCE(r.solar_mw, -1.0) - COALESCE(d.solar_mw, -2.0)) > 1e-3
                    """
                ).fetchone()[0]
                or 0
            )
            results.append(
                {
                    "rule_id": "SOL-005",
                    "domain": "solar",
                    "table": "gold/renewable/india_renewable_observations_hourly.parquet",
                    "rule": "Solar unit/MW consistency between renewable Gold and demand Gold hourly series",
                    "bound_source": "Cross-table MW canonical equality",
                    "checked_rows": total,
                    "invalid_count": mismatch,
                    "suspicious_count": 0,
                    "valid_event_count": 0,
                    "classification": "INVALID" if mismatch > 0 else "PASS",
                    "sample_records": [],
                }
            )

        # SOL-006: Geographic daylight classification mismatch (astronomic_night_flag vs NOAA 7-point elev <= 0)
        geo_mismatch = int((astro_flag != night_verified).sum())
        results.append(
            {
                "rule_id": "SOL-006",
                "domain": "solar",
                "table": "gold/renewable/india_renewable_observations_hourly.parquet",
                "rule": "Geographic daylight flag matches multi-point India NOAA solar elevation <= 0 deg",
                "bound_source": "7-point India bounding grid astronomical twilight verification",
                "checked_rows": total,
                "invalid_count": geo_mismatch,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if geo_mismatch > 0 else "PASS",
                "sample_records": [],
            }
        )

    ren_mod = ref_dir / "gold" / "renewable" / "india_renewable_modeled_hourly.parquet"
    if ren_mod.exists():
        p_mod = _q(ren_mod)
        row = con.execute(
            f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN solar_irradiance_wh_m2 < 0 OR solar_irradiance_wh_m2 > 1361.0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN pv_capacity_factor_modeled < 0 OR pv_capacity_factor_modeled > 1.0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN pv_100kw_modeled_kw < 0 OR pv_100kw_modeled_kw > 100.001 THEN 1 ELSE 0 END)
            FROM read_parquet('{p_mod}')
            """
        ).fetchone()
        total_m, irr_bad, cf_bad, kw_bad = [int(x or 0) for x in row]
        results.append(
            {
                "rule_id": "SOL-003-MOD",
                "domain": "solar",
                "table": "gold/renewable/india_renewable_modeled_hourly.parquet",
                "rule": "Modeled irradiance [0, 1361] W/m2, PV CF [0, 1], and 100kW output [0, 100] kW",
                "bound_source": "Solar constant (1361 W/m2) & modeled 100kW PV nameplate rating",
                "checked_rows": total_m,
                "invalid_count": irr_bad + cf_bad + kw_bad,
                "suspicious_count": 0,
                "valid_event_count": 0,
                "classification": "INVALID" if (irr_bad + cf_bad + kw_bad) > 0 else "PASS",
                "sample_records": [],
            }
        )

    return results
