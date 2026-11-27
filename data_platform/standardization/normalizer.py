"""Standardization transforms: column names, units, timestamps, geography, and data types."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml


@dataclass(frozen=True)
class StandardizationContext:
    """Loaded unit mappings, column mappings, and geography dictionaries."""

    standard_units: dict[str, str]
    conversions: dict[str, dict[str, float]]
    column_mappings: dict[str, dict[str, str]]
    state_aliases: dict[str, str]


def load_standardization_context(
    unit_mappings_path: Path,
    geography_dict_path: Path,
) -> StandardizationContext:
    """Load YAML unit mappings and geography/asset dictionaries."""
    u_raw = yaml.safe_load(unit_mappings_path.read_text(encoding="utf-8")) if unit_mappings_path.exists() else {}
    g_raw = yaml.safe_load(geography_dict_path.read_text(encoding="utf-8")) if geography_dict_path.exists() else {}
    aliases = {str(k).strip().upper(): str(v).strip() for k, v in (g_raw or {}).get("state_aliases", {}).items()}
    return StandardizationContext(
        standard_units=dict((u_raw or {}).get("standard_units", {})),
        conversions=dict((u_raw or {}).get("conversions", {})),
        column_mappings=dict((u_raw or {}).get("column_mappings", {})),
        state_aliases=aliases,
    )


def normalize_snake_case(name: str) -> str:
    """Convert arbitrary column names into clean snake_case identifiers."""
    s = name.strip()
    s = s.replace("(%)", "_pct").replace("%", "_pct")
    s = re.sub(r"[\[\]()/|]+", "_", s)
    s = re.sub(r"[^a-zA-Z0-9_]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_").lower()
    return s or "column"


def parse_excel_serial_or_datetime(series: pd.Series) -> pd.Series:
    """Parse ISO/DD-MM-YYYY/DD.MM.YYYY timestamps or Excel serial numbers into UTC-naive datetime64."""
    s = series.astype(str).str.strip()
    nums = pd.to_numeric(s, errors="coerce")
    is_serial = nums.notna() & (nums > 20000) & (nums < 80000)

    out = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    if is_serial.any():
        out.loc[is_serial] = pd.to_datetime(nums.loc[is_serial], unit="D", origin="1899-12-30", errors="coerce").dt.round("s")

    non_serial = ~is_serial & ~s.isin(["", "None", "nan", "NaN", "NULL"])
    if non_serial.any():
        # Try dayfirst for DD.MM.YYYY / DD-MM-YYYY when slash/dot/dd-mm format detected, else standard
        sample = s.loc[non_serial].iloc[0]
        dayfirst = bool(re.match(r"^\d{2}[.-]\d{2}[.-]\d{4}", sample))
        out.loc[non_serial] = pd.to_datetime(
            s.loc[non_serial],
            format="mixed",
            dayfirst=dayfirst,
            errors="coerce",
        )
    return out


def standardize_state_name(series: pd.Series, aliases: dict[str, str]) -> pd.Series:
    """Map raw state/UT names using the controlled reference dictionary."""
    def _map(val: Any) -> Any:
        if pd.isna(val):
            return None
        txt = str(val).strip()
        if not txt:
            return None
        return aliases.get(txt.upper(), txt.title() if txt.isupper() else txt)

    return series.map(_map)


def standardize_dataframe(
    df: pd.DataFrame,
    mapping_key: str,
    ctx: StandardizationContext,
    preserve_exact_columns: bool = False,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Apply column renaming, type casting, and unit conversions; return (df, column_lineage)."""
    out = df.copy()
    explicit_map = ctx.column_mappings.get(mapping_key, {})
    lineage: dict[str, str] = {}

    if preserve_exact_columns:
        for c in out.columns:
            lineage[str(c)] = str(c)
        return out, lineage

    new_cols: list[str] = []
    seen: dict[str, int] = {}
    for orig in out.columns:
        orig_s = str(orig)
        if orig_s in {"missing_fields_count", "quality_flag", "is_business_key_duplicate", "outlier_flag"}:
            target = orig_s
        elif orig_s in explicit_map:
            target = explicit_map[orig_s]
        else:
            target = normalize_snake_case(orig_s)
        cnt = seen.get(target, 0)
        seen[target] = cnt + 1
        final_col = target if cnt == 0 else f"{target}_{cnt}"
        new_cols.append(final_col)
        lineage[final_col] = orig_s
    out.columns = new_cols

    # Standardize timestamp / date columns
    if "timestamp" in out.columns:
        out["timestamp"] = parse_excel_serial_or_datetime(out["timestamp"])
    elif "date" in out.columns:
        out["date"] = parse_excel_serial_or_datetime(out["date"]).dt.date.astype(str)
    elif {"year", "mo", "dy", "hr"}.issubset(set(out.columns)):
        ts_df = pd.DataFrame(
            {
                "year": pd.to_numeric(out["year"], errors="coerce"),
                "month": pd.to_numeric(out["mo"], errors="coerce"),
                "day": pd.to_numeric(out["dy"], errors="coerce"),
                "hour": pd.to_numeric(out["hr"], errors="coerce"),
            }
        )
        out["timestamp"] = pd.to_datetime(ts_df, errors="coerce")
        lineage["timestamp"] = "YEAR,MO,DY,HR"

    # Standardize state names if present
    for state_col in ("state_name", "state_id", "state"):
        if state_col in out.columns:
            out[state_col] = standardize_state_name(out[state_col], ctx.state_aliases)

    return out, lineage
