"""Read-only SimBench network & asset loader from v5.2 simulation_ready Parquets (DT-1)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import duckdb
import pandas as pd

from digital_twin.assets import build_cat_c71_diesel_asset, build_explicit_demo_assets
from digital_twin.core.config_loader import DTConfig, load_dt_config
from digital_twin.core.exceptions import NetworkLoadError
from digital_twin.core.models import (
    BusSpec,
    DieselAsset,
    LineSpec,
    LoadAsset,
    NetworkModel,
    RESAsset,
    StorageAsset,
    TransformerSpec,
)


class _UnionFind:
    def __init__(self, items: list[str]) -> None:
        self.parent = {x: x for x in items}

    def find(self, x: str) -> str:
        if x not in self.parent:
            self.parent[x] = x
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        # Prefer primary busbar ID (without underscore suffix like _1, _2) as canonical root
        a_aux = "_" in ra.split("Bus ")[-1] if "Bus " in ra else False
        b_aux = "_" in rb.split("Bus ")[-1] if "Bus " in rb else False
        if a_aux and not b_aux:
            self.parent[ra] = rb
        elif b_aux and not a_aux:
            self.parent[rb] = ra
        elif len(ra) <= len(rb):
            self.parent[rb] = ra
        else:
            self.parent[ra] = rb


def _read_parquet(cfg: DTConfig, rel_path: str, where_subnet: str | None = None) -> pd.DataFrame:
    path = (cfg.simbench_dir / rel_path).as_posix()
    with duckdb.connect(":memory:") as con:
        sql = "SELECT * FROM read_parquet(?)"
        if where_subnet is None:
            return con.execute(sql, [path]).df()
        return con.execute(sql + " WHERE subnet = ?", [path, where_subnet]).df()


def load_simbench_network(
    subnet: str | None = None,
    *,
    asset_mode: str | None = None,
    soh_health_factor: float = 1.0,
    cfg: DTConfig | None = None,
) -> NetworkModel:
    """Load an immutable SimBench distribution subnet into a connected ``NetworkModel``.

    Merges terminals bridged by closed switches (``Switch.cond == 1``), resolves ``LineType``
    and ``TransformerType`` electrical impedances, identifies the HV/MV slack bus, and attaches
    either native SimBench assets, Cat C7.1 + optional wind backup, or the explicit demo preset.
    """
    cfg = cfg or load_dt_config()
    sn = subnet or cfg.default_subnet
    mode = asset_mode or cfg.default_asset_mode

    nodes_df = _read_parquet(cfg, "network/Node.parquet", sn)
    if nodes_df.empty:
        raise NetworkLoadError(f"SimBench subnet {sn!r} not found in Node.parquet.")

    lines_df = _read_parquet(cfg, "network/Line.parquet", sn)
    line_types_df = _read_parquet(cfg, "network/LineType.parquet").set_index("id")
    trafos_df = _read_parquet(cfg, "network/Transformer.parquet", sn)
    trafo_types_df = _read_parquet(cfg, "network/TransformerType.parquet").set_index("id")
    switches_df = _read_parquet(cfg, "network/Switch.parquet", sn)
    ext_df = _read_parquet(cfg, "network/ExternalNet.parquet", sn)
    coords_df = _read_parquet(cfg, "network/Coordinates.parquet", sn).set_index("id")
    loads_df = _read_parquet(cfg, "asset_parameters/Load.parquet", sn)
    res_df = _read_parquet(cfg, "asset_parameters/RES.parquet", sn)
    stor_df = _read_parquet(cfg, "asset_parameters/Storage.parquet", sn)

    # Collect any external HV/MV nodes referenced by Transformer or Switch (e.g. MV1.101 Bus 4)
    all_node_ids = set(nodes_df["id"].astype(str))
    for col_df, cols in ((switches_df, ("nodeA", "nodeB")), (trafos_df, ("nodeHV", "nodeLV")), (lines_df, ("nodeA", "nodeB"))):
        for c in cols:
            if c in col_df.columns:
                all_node_ids.update(col_df[c].astype(str).tolist())

    # Fetch external boundary node rows if needed
    ext_node_names = sorted(all_node_ids - set(nodes_df["id"].astype(str)))
    ext_nodes_df = pd.DataFrame()
    if ext_node_names:
        path = (cfg.simbench_dir / "network/Node.parquet").as_posix()
        with duckdb.connect(":memory:") as con:
            ext_nodes_df = con.execute(
                "SELECT * FROM read_parquet(?) WHERE id IN (SELECT unnest(?))",
                [path, ext_node_names],
            ).df()
    combined_nodes = pd.concat([nodes_df, ext_nodes_df], ignore_index=True).drop_duplicates(subset=["id"]).set_index("id")

    uf = _UnionFind(list(all_node_ids))
    for _, sw in switches_df.iterrows():
        cond = bool(int(sw["cond"])) if pd.notna(sw["cond"]) else False
        if cond:
            uf.union(str(sw["nodeA"]), str(sw["nodeB"]))

    groups: dict[str, list[str]] = defaultdict(list)
    for nid in sorted(all_node_ids):
        groups[uf.find(nid)].append(nid)

    # Determine slack bus cleanly: ExternalNet -> else HV side of feeder transformer
    slack_bus_id = None
    if not ext_df.empty:
        slack_bus_id = uf.find(str(ext_df.iloc[0]["node"]))
    elif not trafos_df.empty:
        slack_bus_id = uf.find(str(trafos_df.iloc[0]["nodeHV"]))
    else:
        slack_bus_id = uf.find(str(nodes_df.iloc[0]["id"]))

    buses: dict[str, BusSpec] = {}
    for bus_id, members in sorted(groups.items()):
        sub_nodes = combined_nodes.loc[[m for m in members if m in combined_nodes.index]]
        if sub_nodes.empty:
            continue
        vm_r = float(sub_nodes["vmR"].max())
        vm_min = float(sub_nodes["vmMin"].min()) if pd.notna(sub_nodes["vmMin"].min()) else cfg.voltage_min_pu
        vm_max = float(sub_nodes["vmMax"].max()) if pd.notna(sub_nodes["vmMax"].max()) else cfg.voltage_max_pu
        coord_id = str(sub_nodes.iloc[0]["coordID"]) if "coordID" in sub_nodes.columns else ""
        x_c = float(coords_df.loc[coord_id, "x"]) if coord_id in coords_df.index else None
        y_c = float(coords_df.loc[coord_id, "y"]) if coord_id in coords_df.index else None
        buses[bus_id] = BusSpec(
            bus_id=bus_id,
            voltage_kv=vm_r,
            vm_min_pu=vm_min,
            vm_max_pu=vm_max,
            is_slack=(bus_id == slack_bus_id),
            subnet=str(sub_nodes.iloc[0]["subnet"]),
            raw_node_ids=tuple(sorted(members)),
            x_coord=x_c,
            y_coord=y_c,
        )

    lines: dict[str, LineSpec] = {}
    for _, row in lines_df.iterrows():
        lt_id = str(row["type"])
        lt = line_types_df.loc[lt_id]
        lines[str(row["id"])] = LineSpec(
            line_id=str(row["id"]),
            from_bus=uf.find(str(row["nodeA"])),
            to_bus=uf.find(str(row["nodeB"])),
            line_type=lt_id,
            length_km=float(row["length"]),
            r_ohm_per_km=float(lt["r"]),
            x_ohm_per_km=float(lt["x"]),
            b_us_per_km=float(lt["b"]),
            i_max_ka=float(lt["iMax"]) / 1000.0 if float(lt["iMax"]) > 10.0 else float(lt["iMax"]),
            loading_max_pct=float(row["loadingMax"]),
            in_service=True,
        )

    # Note: Verify iMax unit! NAYY 4x150SE has iMax=270.0 -> 270 Amperes = 0.270 kA!
    # Above conversion (> 10.0 => divide by 1000.0 -> 0.270 kA) converts A -> kA uniformly!

    transformers: dict[str, TransformerSpec] = {}
    for _, row in trafos_df.iterrows():
        tt_id = str(row["type"])
        tt = trafo_types_df.loc[tt_id]
        transformers[str(row["id"])] = TransformerSpec(
            trafo_id=str(row["id"]),
            hv_bus=uf.find(str(row["nodeHV"])),
            lv_bus=uf.find(str(row["nodeLV"])),
            s_mva=float(tt["sR"]),
            vm_hv_kv=float(tt["vmHV"]),
            vm_lv_kv=float(tt["vmLV"]),
            vm_imp_pct=float(tt["vmImp"]),
            p_cu_kw=float(tt["pCu"]),
            p_fe_kw=float(tt["pFe"]),
            tap_pos=float(row["tappos"]) if pd.notna(row["tappos"]) else 0.0,
            d_vm_pct=float(tt["dVm"]) if pd.notna(tt["dVm"]) else 2.5,
            loading_max_pct=float(row["loadingMax"]),
            in_service=True,
        )

    # Identify LV feeder root bus (LV side of trafo) vs non-slack load buses
    lv_buses = [b.bus_id for b in buses.values() if not b.is_slack]
    primary_lv_bus = transformers[next(iter(transformers))].lv_bus if transformers else lv_buses[0]

    loads: dict[str, LoadAsset] = {}
    for _, row in loads_df.iterrows():
        b_id = uf.find(str(row["node"]))
        loads[str(row["id"])] = LoadAsset(
            load_id=str(row["id"]),
            bus_id=b_id,
            p_nominal_kw=float(row["pLoad"]) * 1000.0,
            q_nominal_kvar=float(row["qLoad"]) * 1000.0,
            profile_name=str(row["profile"]),
            critical_share=0.45,
            provenance=f"simbench_v5.2:{sn}",
        )

    res_units: dict[str, RESAsset] = {}
    storage_units: dict[str, StorageAsset] = {}
    diesel_units: dict[str, DieselAsset] = {}

    if mode == "indian_microgrid_95kw_demo":
        res_units, storage_units, diesel_units = build_explicit_demo_assets(
            cfg,
            solar_bus=lv_buses[min(1, len(lv_buses) - 1)],
            wind_bus=lv_buses[min(2, len(lv_buses) - 1)],
            storage_bus=primary_lv_bus,
            diesel_bus=primary_lv_bus,
            soh_health_factor=soh_health_factor,
        )
    else:
        for _, row in res_df.iterrows():
            r_type = "wind" if "WP" in str(row["type"]).upper() or "WIND" in str(row["type"]).upper() else "solar"
            res_units[str(row["id"])] = RESAsset(
                res_id=str(row["id"]),
                bus_id=uf.find(str(row["node"])),
                res_type=r_type,
                p_rated_kw=float(row["pRES"]) * 1000.0,
                profile_name=str(row["profile"]),
                provenance=f"simbench_v5.2:{sn}",
            )
        b_ref = cfg.verified_equipment["battery"]
        for _, row in stor_df.iterrows():
            p_lim = max(abs(float(row["pMin"])), abs(float(row["pMax"])), float(row["sR"])) * 1000.0
            e_kwh = float(row["eStore"]) * 1000.0
            eta = float(row["etaStore"]) if pd.notna(row["etaStore"]) else 0.95
            storage_units[str(row["id"])] = StorageAsset(
                storage_id=str(row["id"]),
                bus_id=uf.find(str(row["node"])),
                energy_capacity_kwh=e_kwh,
                max_charge_kw=p_lim,
                max_discharge_kw=p_lim,
                charge_efficiency=eta,
                discharge_efficiency=eta,
                soc_min_ratio=float(b_ref["min_soc_ratio"]),
                soc_max_ratio=float(b_ref["max_soc_ratio"]),
                soc_initial_ratio=0.50,
                soh_health_factor=float(soh_health_factor),
                provenance=f"simbench_v5.2:{sn}",
            )

        if mode in ("simbench_lv1_with_cat_backup", "simbench_lv1_hybrid_india_wind"):
            diesel_units["cat_c7_1_200kw"] = build_cat_c71_diesel_asset(cfg, primary_lv_bus)
            if mode == "simbench_lv1_hybrid_india_wind":
                res_units["IEA_WIND_85KW_SCALED"] = RESAsset(
                    res_id="IEA_WIND_85KW_SCALED",
                    bus_id=lv_buses[-1],
                    res_type="wind",
                    p_rated_kw=float(cfg.assumptions["wind_microgrid_demo_kw"]["value"]),
                    profile_name="ML_WIND_NORMALIZED",
                    provenance="india_equipment_scaled_estimate",
                )

    # Grid transformer import/export cap (e.g. 0.16 MVA * 1000 = 160 kW nominal if trafo present)
    if transformers:
        trafo_kw_cap = sum(t.s_mva * 1000.0 for t in transformers.values())
    else:
        trafo_kw_cap = max(sum(l.p_nominal_kw for l in loads.values()) * 2.0, 500.0)

    return NetworkModel(
        subnet=sn,
        asset_mode=mode,
        slack_bus_id=slack_bus_id,
        buses=buses,
        lines=lines,
        transformers=transformers,
        loads=loads,
        res_units=res_units,
        storage_units=storage_units,
        diesel_units=diesel_units,
        raw_switches_count=int(len(switches_df)),
        raw_nodes_count=int(len(combined_nodes)),
        grid_import_limit_kw=round(trafo_kw_cap, 3),
        grid_export_limit_kw=round(trafo_kw_cap, 3),
        metadata={
            "benchmark_origin": "SimBench_German_Benchmark",
            "warning": "SimBench is a static 50Hz German benchmark network; live Indian forecasts are shape-scaled safely.",
            "soh_health_factor_applied": float(soh_health_factor),
            "transformer_kv_levels": [(t.vm_hv_kv, t.vm_lv_kv) for t in transformers.values()],
        },
    )
