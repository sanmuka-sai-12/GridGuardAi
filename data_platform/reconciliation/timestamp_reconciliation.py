"""Cross-layer timestamp, UTC/IST offset, and split chronology reconciliation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def _q(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "''")


def reconcile_timestamps_and_timezones(con: duckdb.DuckDBPyConnection, ref_dir: Path) -> list[dict[str, Any]]:
    """Verify exact UTC+05:30 IST alignment and forecasting train/val/test strict chronological order."""
    checks: list[dict[str, Any]] = []

    # 1. External weather UTC vs IST offset == +19800 seconds
    wx_ext = ref_dir / "gold" / "weather" / "india_weather_external_hourly.parquet"
    if wx_ext.exists():
        bad = int(
            con.execute(
                f"SELECT COUNT(*) FROM read_parquet('{_q(wx_ext)}') WHERE ABS(EPOCH(timestamp_ist - timestamp_utc) - 19800) > 1"
            ).fetchone()[0]
            or 0
        )
        checks.append(
            {
                "check_id": "REC-TZ-001",
                "scope": "weather_external_utc_ist_offset",
                "metric": f"offset_mismatches_neq_19800s={bad}",
                "status": "PASS" if bad == 0 else "FAIL",
            }
        )

    # 2. NASA POWER hourly ts_utc vs ts_ist (TIMESTAMP WITH TIME ZONE: same physical instant => EPOCH diff == 0)
    wx_np = ref_dir / "gold" / "weather" / "india_weather_hourly.parquet"
    if wx_np.exists():
        bad = int(
            con.execute(
                f"SELECT COUNT(*) FROM read_parquet('{_q(wx_np)}') WHERE ts_utc IS NOT NULL AND ts_ist IS NOT NULL AND ABS(EPOCH(ts_ist - ts_utc)) > 1"
            ).fetchone()[0]
            or 0
        )
        checks.append(
            {
                "check_id": "REC-TZ-002",
                "scope": "nasa_power_utc_ist_offset",
                "metric": f"tz_aware_instant_mismatches_gt_1s={bad}",
                "status": "PASS" if bad == 0 else "FAIL",
            }
        )

    # 3. Check forecasting ModelReady tasks split non-overlap (max(train_ts) <= min(val_ts), max(val_ts) <= min(test_ts))
    mr_root = ref_dir / "model_ready"
    for task_dir in sorted(mr_root.iterdir()):
        if not task_dir.is_dir() or task_dir.name == "nasa_battery_soh_cell_grouped":
            continue
        tr_p, va_p, te_p = task_dir / "train.parquet", task_dir / "val.parquet", task_dir / "test.parquet"
        if not (tr_p.exists() and va_p.exists() and te_p.exists()):
            continue
        cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_q(tr_p)}')").fetchall()]
        t_col = "target_time" if "target_time" in cols else next((c for c in ("timestamp", "timestamp_hour", "timestamp_utc", "date") if c in cols), None)
        if not t_col:
            continue
        tr_max = con.execute(f'SELECT MAX("{t_col}") FROM read_parquet(\'{_q(tr_p)}\')').fetchone()[0]
        va_min, va_max = con.execute(f'SELECT MIN("{t_col}"), MAX("{t_col}") FROM read_parquet(\'{_q(va_p)}\')').fetchone()
        te_min = con.execute(f'SELECT MIN("{t_col}") FROM read_parquet(\'{_q(te_p)}\')').fetchone()[0]
        ordered = (tr_max < va_min) and (va_max < te_min)
        checks.append(
            {
                "check_id": f"REC-TZ-SPLIT-{task_dir.name[:10].upper()}",
                "scope": f"model_ready/{task_dir.name}",
                "metric": f"train_max={tr_max}, val=[{va_min}..{va_max}], test_min={te_min}",
                "status": "PASS" if ordered else "FAIL",
            }
        )

    return checks
