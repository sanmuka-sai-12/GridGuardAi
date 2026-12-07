"""Topology graph builder, islanding detector, and N-1 contingency evaluator (DT-1)."""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from digital_twin.core.models import NetworkModel


@dataclass(frozen=True)
class TopologyAnalysis:
    subnet: str
    total_buses: int
    connected_buses: list[str]
    islanded_buses: list[str]
    n_components: int
    is_fully_connected: bool
    is_radial_main_component: bool
    active_lines: list[str]
    outaged_lines: list[str]
    unmatched_outage_ids: list[str]
    islanded_load_kw: float
    islanded_loads: list[str]


def build_topology_graph(
    network: NetworkModel,
    *,
    outage_lines: list[str] | tuple[str, ...] = (),
) -> tuple[nx.Graph, list[str], list[str]]:
    """Construct undirected electrical ``nx.Graph`` excluding specified outaged lines/trafos."""
    outage_set = set(outage_lines)
    matched_outages: list[str] = []
    g = nx.Graph()
    for b_id, bus in network.buses.items():
        g.add_node(b_id, voltage_kv=bus.voltage_kv, is_slack=bus.is_slack)

    for l_id, line in network.lines.items():
        if not line.in_service or l_id in outage_set:
            matched_outages.append(l_id)
            continue
        g.add_edge(line.from_bus, line.to_bus, branch_id=l_id, kind="line", length_km=line.length_km)

    for t_id, trafo in network.transformers.items():
        if not trafo.in_service or t_id in outage_set:
            matched_outages.append(t_id)
            continue
        g.add_edge(trafo.hv_bus, trafo.lv_bus, branch_id=t_id, kind="transformer", s_mva=trafo.s_mva)

    unmatched = sorted(outage_set - set(matched_outages))
    return g, sorted(matched_outages), unmatched


def analyze_topology(
    network: NetworkModel,
    *,
    outage_lines: list[str] | tuple[str, ...] = (),
    grid_available: bool = True,
) -> TopologyAnalysis:
    """Analyze connectivity, slack-bus reachability, radiality, and islanded loads."""
    g, matched_outages, unmatched = build_topology_graph(network, outage_lines=outage_lines)
    components = list(nx.connected_components(g))
    if not grid_available:
        connected: set[str] = set()
    else:
        connected = nx.node_connected_component(g, network.slack_bus_id) if network.slack_bus_id in g else set()

    islanded = sorted(set(network.buses.keys()) - connected)
    main_sub = g.subgraph(connected)
    is_radial = nx.is_tree(main_sub) if len(main_sub) > 1 else True

    isl_set = set(islanded)
    isl_loads = [l.load_id for l in network.loads.values() if l.bus_id in isl_set]
    isl_load_kw = sum(l.p_nominal_kw for l in network.loads.values() if l.bus_id in isl_set)
    active_lines = [l_id for l_id in network.lines if l_id not in set(matched_outages)]

    return TopologyAnalysis(
        subnet=network.subnet,
        total_buses=len(network.buses),
        connected_buses=sorted(connected),
        islanded_buses=islanded,
        n_components=len(components),
        is_fully_connected=(len(islanded) == 0),
        is_radial_main_component=is_radial,
        active_lines=sorted(active_lines),
        outaged_lines=matched_outages,
        unmatched_outage_ids=unmatched,
        islanded_load_kw=round(isl_load_kw, 3),
        islanded_loads=sorted(isl_loads),
    )
