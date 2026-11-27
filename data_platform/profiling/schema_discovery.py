"""Schema discovery, type suggestion, PK/FK candidate detection, and fingerprinting."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import duckdb

SIMBENCH_STRING_ID_COLS: set[str] = {
    "id",
    "node",
    "nodeA",
    "nodeB",
    "nodeHV",
    "nodeLV",
    "type",
    "profile",
    "substation",
    "coordID",
    "subnet",
    "voltLvl",
    "element1",
    "element2",
    "variable",
    "calc_type",
    "autoTapSide",
    "tapside",
    "Study Case",
}

SIMBENCH_FK_HINTS: dict[tuple[str, str], str] = {
    ("Load", "node"): "Node.id",
    ("RES", "node"): "Node.id",
    ("Storage", "node"): "Node.id",
    ("PowerPlant", "node"): "Node.id",
    ("ExternalNet", "node"): "Node.id",
    ("Line", "nodeA"): "Node.id",
    ("Line", "nodeB"): "Node.id",
    ("Line", "type"): "LineType.id",
    ("Switch", "nodeA"): "Node.id",
    ("Switch", "nodeB"): "Node.id",
    ("Switch", "substation"): "Substation.id",
    ("Transformer", "nodeHV"): "Node.id",
    ("Transformer", "nodeLV"): "Node.id",
    ("Transformer", "type"): "TransformerType.id",
    ("Transformer", "substation"): "Substation.id",
    ("Node", "coordID"): "Coordinates.id",
    ("Node", "substation"): "Substation.id",
}


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def compute_schema_fingerprint(columns: list[dict[str, Any]]) -> str:
    """Compute a deterministic SHA-256 fingerprint from column names and inferred types."""
    canonical = [{"name": c["name"], "inferred_type": c["inferred_type"]} for c in columns]
    return hashlib.sha256(json.dumps(canonical, sort_keys=True).encode("utf-8")).hexdigest()


def _infer_semantic_role(col_name: str, inferred_type: str, dataset_family: str) -> str:
    low = col_name.lower()
    if low in {"date", "time", "timestamp", "year", "mo", "dy", "hr"} or inferred_type == "datetime":
        return "timestamp"
    if col_name in SIMBENCH_STRING_ID_COLS or low.endswith("_id") or low in {"id", "plant_name", "unit", "name"}:
        return "identifier"
    if low.startswith("__empty_col") or low.startswith("unnamed"):
        return "metadata"
    if low.endswith("_flag") or low in {"state", "state_id", "zone_name", "technology", "fuel1", "fuel2"}:
        return "categorical"
    if inferred_type in {"integer", "float"}:
        return "measurement"
    if dataset_family == "diesel_equipment" and low == "text":
        return "text"
    return "categorical" if inferred_type == "string" else "measurement"


def discover_table_schema(
    con: duckdb.DuckDBPyConnection,
    parquet_path: str,
    dataset_family: str,
    table_stem: str,
    row_count: int,
    col_stats: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    """Infer column types, semantic roles, PK/FK candidates, and schema fingerprint."""
    escaped = parquet_path.replace("'", "''")
    col_names = [c["name"] for c in col_stats]

    # Sample up to 2000 rows for type checks in batches to avoid giant SQL queries
    type_map: dict[str, str] = {}
    batch_size = 35
    for start in range(0, len(col_names), batch_size):
        batch = col_names[start : start + batch_size]
        exprs: list[str] = []
        for col in batch:
            q = _quote_ident(col)
            alias = col.replace('"', "_")
            clean = f"NULLIF(NULLIF(TRIM(CAST({q} AS VARCHAR)), ''), 'NULL')"
            exprs.append(f"COUNT({clean}) AS \"nn__{alias}\"")
            exprs.append(f"COUNT(TRY_CAST({clean} AS BIGINT)) AS \"int__{alias}\"")
            exprs.append(f"COUNT(TRY_CAST({clean} AS DOUBLE)) AS \"flt__{alias}\"")
            exprs.append(
                f"COUNT(COALESCE(TRY_CAST({clean} AS TIMESTAMP), "
                f"TRY_STRPTIME({clean}, '%d.%m.%Y %H:%M'), "
                f"TRY_STRPTIME({clean}, '%d-%m-%Y %H:%M:%S'))) AS \"dt__{alias}\""
            )
            exprs.append(
                f"COUNT(CASE WHEN LOWER({clean}) IN ('true','false','0','1') THEN 1 END) AS \"bool__{alias}\""
            )

        sql = f"SELECT {', '.join(exprs)} FROM (SELECT * FROM read_parquet('{escaped}') LIMIT 2000) t"
        row = con.execute(sql).fetchone()
        idx = 0
        for col in batch:
            nn = int(row[idx] or 0)
            n_int = int(row[idx + 1] or 0)
            n_flt = int(row[idx + 2] or 0)
            n_dt = int(row[idx + 3] or 0)
            n_bool = int(row[idx + 4] or 0)
            idx += 5

            if dataset_family == "simbench" and col in SIMBENCH_STRING_ID_COLS:
                inferred = "string"
            elif nn == 0:
                inferred = "string"
            elif col.lower() in {"date", "time", "timestamp"} and n_dt >= nn * 0.8:
                inferred = "datetime"
            elif n_dt == nn and col.lower() not in {"year", "mo", "dy", "hr", "unit"} and n_flt < nn:
                inferred = "datetime"
            elif n_int == nn:
                inferred = "integer"
            elif n_flt == nn:
                inferred = "float"
            elif n_bool == nn and col.lower().endswith("_flag"):
                inferred = "boolean"
            else:
                inferred = "string"
            type_map[col] = inferred

    columns_schema: list[dict[str, Any]] = []
    for stat in col_stats:
        cname = str(stat["name"])
        inferred_type = type_map.get(cname, "string")
        null_cnt = int(stat["null_count"])
        uniq_cnt = int(stat["unique_count"])
        is_pk = bool(
            row_count > 0
            and null_cnt == 0
            and uniq_cnt == row_count
            and (cname.lower() in {"id", "name", "date", "time", "timestamp", "study case"} or cname.lower().endswith("_id"))
        )
        fk_target = SIMBENCH_FK_HINTS.get((table_stem, cname), "") if dataset_family == "simbench" else ""

        columns_schema.append(
            {
                "name": cname,
                "inferred_type": inferred_type,
                "semantic_role": _infer_semantic_role(cname, inferred_type, dataset_family),
                "nullable": null_cnt > 0,
                "null_pct": float(stat["null_pct"]),
                "unique_count": uniq_cnt,
                "is_pk_candidate": is_pk,
                "fk_target": fk_target,
                "unit": "",
            }
        )

    fingerprint = compute_schema_fingerprint(columns_schema)
    return columns_schema, fingerprint
