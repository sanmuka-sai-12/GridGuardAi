"""Versioned Pandera DataFrameSchema builders driven by config/quality_rules/*.yaml."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pandera.pandas as pa
import yaml


@dataclass(frozen=True)
class ContractSpec:
    """Resolved Pandera contract paired with its rule metadata."""

    contract_name: str
    version: str
    dataset_family: str
    schema: pa.DataFrameSchema
    rule_summary: dict[str, Any]


def load_quality_rules(quality_rules_dir: Path) -> dict[str, dict[str, Any]]:
    """Load all YAML quality rule files keyed by dataset_family."""
    rules: dict[str, dict[str, Any]] = {}
    if not quality_rules_dir.exists():
        return rules
    for yaml_path in sorted(quality_rules_dir.glob("*.yaml")):
        payload = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        family = str(payload.get("dataset_family", yaml_path.stem))
        rules[family] = payload
    return rules


def _clean_series_to_numeric(series: pd.Series, sentinels: set[float]) -> tuple[pd.Series, pd.Series]:
    """Return (numeric_values_with_nan, non_empty_mask) excluding NULL/empty and sentinels."""
    s_str = series.astype(str).str.strip()
    non_empty = ~s_str.isin(["", "NULL", "null", "None", "nan", "NaN"])
    nums = pd.to_numeric(s_str.where(non_empty, np.nan), errors="coerce")
    if sentinels:
        is_sentinel = nums.isin(sentinels)
        nums = nums.where(~is_sentinel, np.nan)
        non_empty = non_empty & ~is_sentinel
    return nums, non_empty


def _make_numeric_parseable_check(sentinels: set[float]) -> pa.Check:
    def _check(series: pd.Series) -> pd.Series:
        nums, non_empty = _clean_series_to_numeric(series, sentinels)
        return (~non_empty) | nums.notna()

    return pa.Check(_check, element_wise=False, name="numeric_parseable")


def _make_range_check(low: float, high: float, sentinels: set[float]) -> pa.Check:
    def _check(series: pd.Series) -> pd.Series:
        nums, _ = _clean_series_to_numeric(series, sentinels)
        return nums.isna() | ((nums >= low) & (nums <= high))

    return pa.Check(_check, element_wise=False, name=f"range[{low}, {high}]")


def _make_non_negative_check(sentinels: set[float]) -> pa.Check:
    def _check(series: pd.Series) -> pd.Series:
        nums, _ = _clean_series_to_numeric(series, sentinels)
        return nums.isna() | (nums >= 0.0)

    return pa.Check(_check, element_wise=False, name="non_negative")


def _make_timestamp_check(allow_excel_serial: bool = False) -> pa.Check:
    def _check(series: pd.Series) -> pd.Series:
        s_str = series.astype(str).str.strip()
        non_empty = ~s_str.isin(["", "NULL", "null", "None", "nan", "NaN"])
        parsed = pd.to_datetime(s_str.where(non_empty, None), format="mixed", errors="coerce")
        valid = non_empty & parsed.notna()
        if allow_excel_serial:
            nums = pd.to_numeric(s_str, errors="coerce")
            valid = valid | (non_empty & nums.notna() & (nums > 20000) & (nums < 80000))
        return valid

    return pa.Check(_check, element_wise=False, name="valid_non_empty_timestamp")


def _make_non_empty_string_check() -> pa.Check:
    def _check(series: pd.Series) -> pd.Series:
        s_str = series.astype(str).str.strip()
        return ~s_str.isin(["", "NULL", "null", "None", "nan", "NaN"])

    return pa.Check(_check, element_wise=False, name="non_empty_required")


def _make_cross_column_le_check(left: str, right: str) -> pa.Check:
    def _check(df: pd.DataFrame) -> pd.Series:
        if left not in df.columns or right not in df.columns:
            return pd.Series(True, index=df.index)
        l_num, _ = _clean_series_to_numeric(df[left], set())
        r_num, _ = _clean_series_to_numeric(df[right], set())
        both = l_num.notna() & r_num.notna()
        return (~both) | (l_num <= r_num)

    return pa.Check(_check, element_wise=False, name=f"cross_col:{left}<={right}")


def _resolve_rule_block(
    family: str,
    table_key: str,
    rules_by_family: dict[str, dict[str, Any]],
) -> tuple[str, str, dict[str, Any]]:
    """Select the exact YAML rule dictionary for a given table."""
    low_key = table_key.lower()
    stem = Path(table_key.split("::")[0]).stem
    sheet = table_key.split("::")[1] if "::" in table_key else ""

    if family == "weather":
        block = rules_by_family.get("weather", {})
        sub = "telangana" if "telangana.csv" in low_key else "nasa_power"
        return f"weather.{sub}", str(block.get("version", "1.0.0")), dict(block.get("tables", {}).get(sub, {}))

    if family == "demand":
        block = rules_by_family.get("demand", {})
        if low_key.endswith(".csv"):
            sub = "daily_state"
        elif sheet == "Report":
            sub = "nldc_report"
        elif sheet == "Sheet1":
            sub = "nldc_sheet1"
        else:
            sub = "nldc_sheet2"
        return f"demand.{sub}", str(block.get("version", "1.0.0")), dict(block.get("tables", {}).get(sub, {}))

    if family == "battery":
        block = rules_by_family.get("battery", {})
        return "battery.daily_log", str(block.get("version", "1.0.0")), dict(block)

    if family == "diesel":
        block = rules_by_family.get("diesel", {})
        sub = "chetna_daily" if "daily" in low_key else "chetna_inventory"
        return f"diesel.{sub}", str(block.get("version", "1.0.0")), dict(block.get("tables", {}).get(sub, {}))

    if family == "simbench":
        block = rules_by_family.get("simbench", {})
        tbl_rules = block.get("tables", {}).get(stem)
        if tbl_rules is not None:
            return f"simbench.{stem}", str(block.get("version", "1.0.0")), dict(tbl_rules)
        return f"simbench.{stem}_generic", str(block.get("version", "1.0.0")), {"required_columns": ["id"] if "Profile" not in stem and stem != "StudyCases" else []}

    if family in {"solar_equipment", "wind_equipment", "diesel_equipment"}:
        block = rules_by_family.get("equipment", {})
        if "cec modules" in low_key:
            sub = "cec_modules"
        elif "cec inverters" in low_key:
            sub = "cec_inverters"
        elif "iea_reference" in low_key:
            sub = "iea_wind_curve"
        elif "fuel_curve" in low_key:
            sub = "cat_fuel_curve"
        else:
            return f"{family}.pdf_manual", str(block.get("version", "1.0.0")), {"required_columns": ["page_number", "text"]}
        return f"{family}.{sub}", str(block.get("version", "1.0.0")), dict(block.get("tables", {}).get(sub, {}))

    if family in rules_by_family:
        block = rules_by_family[family]
        ver = str(block.get("version", "1.0.0"))
        if "tables" in block:
            tables_map: dict[str, Any] = block["tables"]
            for tkey, trule in tables_map.items():
                if tkey != "default" and tkey.lower() in low_key:
                    return f"{family}.{tkey}", ver, dict(trule)
            if "default" in tables_map:
                return f"{family}.default", ver, dict(tables_map["default"])
        return f"{family}.rule", ver, dict(block)

    return f"{family}.generic", "1.0.0", {}


def build_contract_for_table(
    dataset_family: str,
    table_key: str,
    rules_by_family: dict[str, dict[str, Any]],
) -> ContractSpec:
    """Build a Pandera ``DataFrameSchema`` for ``table_key`` from YAML quality rules."""
    contract_name, version, rule = _resolve_rule_block(dataset_family, table_key, rules_by_family)
    sentinels = {float(v) for v in rule.get("sentinel_values", [])}
    allow_excel_serial = contract_name in {"demand.nldc_sheet1", "demand.nldc_sheet2"}

    columns: dict[str, pa.Column] = {}
    req_cols = set(rule.get("required_columns", []))
    ts_cols = set(rule.get("timestamp_columns", []))
    num_cols = set(rule.get("numeric_columns", []))
    non_neg_cols = set(rule.get("non_negative_columns", []))
    ranges: dict[str, list[float]] = dict(rule.get("ranges", {}))
    id_cols = set(rule.get("string_id_columns", []))

    all_cols = req_cols | ts_cols | num_cols | non_neg_cols | set(ranges.keys()) | id_cols
    for col in sorted(all_cols):
        checks: list[pa.Check] = []
        if col in id_cols:
            checks.append(_make_non_empty_string_check())
        if col in ts_cols:
            checks.append(_make_timestamp_check(allow_excel_serial=allow_excel_serial))
        if col in num_cols or col in non_neg_cols or col in ranges:
            checks.append(_make_numeric_parseable_check(sentinels))
        if col in non_neg_cols:
            checks.append(_make_non_negative_check(sentinels))
        if col in ranges:
            lo, hi = float(ranges[col][0]), float(ranges[col][1])
            checks.append(_make_range_check(lo, hi, sentinels))

        columns[col] = pa.Column(
            dtype=None,
            nullable=True,
            required=col in req_cols,
            checks=checks,
        )

    df_checks: list[pa.Check] = []
    for cc in rule.get("cross_column_checks", []):
        if cc.get("op") == "<=":
            df_checks.append(_make_cross_column_le_check(str(cc["left"]), str(cc["right"])))

    schema = pa.DataFrameSchema(
        columns=columns,
        checks=df_checks,
        strict=False,
        coerce=False,
        name=contract_name,
    )
    return ContractSpec(
        contract_name=contract_name,
        version=version,
        dataset_family=dataset_family,
        schema=schema,
        rule_summary=rule,
    )


def export_contract_catalog(
    quality_rules_dir: Path,
    catalog_contracts_dir: Path,
) -> list[str]:
    """Write versioned JSON snapshots of all family contracts into ``catalog/contracts``."""
    rules = load_quality_rules(quality_rules_dir)
    catalog_contracts_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for family, payload in sorted(rules.items()):
        ver = str(payload.get("version", "1.0.0"))
        out = catalog_contracts_dir / f"{family}_contract_v{ver}.json"
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        written.append(out.name)
    return written
