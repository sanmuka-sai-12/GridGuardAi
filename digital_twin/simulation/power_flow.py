"""Exact AC Newton-Raphson & Linearized DC Power-Flow solver for SimBench grids (DT-1 & DT-6)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from digital_twin.core.models import NetworkModel
from digital_twin.topology import analyze_topology


@dataclass
class PowerFlowResult:
    converged: bool
    iterations: int
    max_mismatch_pu: float
    bus_voltages_pu: dict[str, float]
    bus_angles_deg: dict[str, float]
    line_loading_pct: dict[str, float]
    trafo_loading_pct: dict[str, float]
    slack_import_kw: float
    slack_import_kvar: float
    total_losses_kw: float
    min_voltage_pu: float
    max_voltage_pu: float
    max_line_loading_pct: float
    max_trafo_loading_pct: float
    islanded_buses: list[str]
    voltage_violations: list[dict[str, Any]] = field(default_factory=list)
    line_violations: list[dict[str, Any]] = field(default_factory=list)
    trafo_violations: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_grid_feasible(self) -> bool:
        return (
            self.converged
            and len(self.islanded_buses) == 0
            and len(self.voltage_violations) == 0
            and len(self.line_violations) == 0
            and len(self.trafo_violations) == 0
        )


def solve_ac_power_flow(
    network: NetworkModel,
    bus_p_inj_kw: dict[str, float],
    bus_q_inj_kvar: dict[str, float] | None = None,
    *,
    outage_lines: list[str] | tuple[str, ...] = (),
    grid_available: bool = True,
    slack_v_pu: float = 1.0,
    s_base_mva: float = 1.0,
    max_iter: int = 30,
    tol: float = 1e-7,
) -> PowerFlowResult:
    """Solve balanced 3-phase AC Newton-Raphson power flow on connected SimBench buses.

    Injection sign convention: positive ``bus_p_inj_kw[b]`` = net generation into bus ``b``
    (generation - load); negative = net consumption.
    """
    bus_q_inj_kvar = bus_q_inj_kvar or {}
    topo = analyze_topology(network, outage_lines=outage_lines, grid_available=grid_available)
    outage_set = set(outage_lines)

    if not grid_available or network.slack_bus_id not in topo.connected_buses:
        return PowerFlowResult(
            converged=False,
            iterations=0,
            max_mismatch_pu=float("inf"),
            bus_voltages_pu={b: 0.0 for b in network.buses},
            bus_angles_deg={b: 0.0 for b in network.buses},
            line_loading_pct={l: 0.0 for l in network.lines},
            trafo_loading_pct={t: 0.0 for t in network.transformers},
            slack_import_kw=0.0,
            slack_import_kvar=0.0,
            total_losses_kw=0.0,
            min_voltage_pu=0.0,
            max_voltage_pu=0.0,
            max_line_loading_pct=0.0,
            max_trafo_loading_pct=0.0,
            islanded_buses=list(network.buses.keys()),
            voltage_violations=[{"bus_id": b, "v_pu": 0.0, "reason": "grid_slack_unavailable"} for b in network.buses],
        )

    conn_buses = topo.connected_buses
    n = len(conn_buses)
    b_idx = {b: i for i, b in enumerate(conn_buses)}
    slack_i = b_idx[network.slack_bus_id]
    pq_indices = [i for i in range(n) if i != slack_i]

    y_bus = np.zeros((n, n), dtype=complex)
    line_stamps: list[tuple[str, int, int, complex, complex, float, float]] = []
    trafo_stamps: list[tuple[str, int, int, complex, float, float, float]] = []

    for l_id, line in network.lines.items():
        if not line.in_service or l_id in outage_set:
            continue
        if line.from_bus not in b_idx or line.to_bus not in b_idx:
            continue
        u, v = b_idx[line.from_bus], b_idx[line.to_bus]
        v_base = network.buses[line.from_bus].voltage_kv
        z_base = (v_base ** 2) / s_base_mva
        r_pu = max(line.r_ohm_per_km * line.length_km / z_base, 1e-8)
        x_pu = line.x_ohm_per_km * line.length_km / z_base
        b_pu = (line.b_us_per_km * 1e-6 * line.length_km) * z_base
        y_s = 1.0 / complex(r_pu, x_pu)
        y_sh = complex(0.0, 0.5 * b_pu)
        y_bus[u, u] += y_s + y_sh
        y_bus[v, v] += y_s + y_sh
        y_bus[u, v] -= y_s
        y_bus[v, u] -= y_s
        i_base_ka = s_base_mva / (np.sqrt(3.0) * v_base)
        line_stamps.append((l_id, u, v, y_s, y_sh, i_base_ka, line.i_max_ka))

    for t_id, tr in network.transformers.items():
        if not tr.in_service or t_id in outage_set:
            continue
        if tr.hv_bus not in b_idx or tr.lv_bus not in b_idx:
            continue
        h, lv = b_idx[tr.hv_bus], b_idx[tr.lv_bus]
        z_pu = (tr.vm_imp_pct / 100.0) * (s_base_mva / max(tr.s_mva, 1e-4))
        r_pu = (tr.p_cu_kw / 1000.0 / max(tr.s_mva, 1e-4)) * (s_base_mva / max(tr.s_mva, 1e-4))
        x_pu = float(np.sqrt(max(z_pu ** 2 - r_pu ** 2, 1e-10)))
        y_t = 1.0 / complex(r_pu, x_pu)
        tap = 1.0 + tr.tap_pos * (tr.d_vm_pct / 100.0)
        y_bus[h, h] += y_t / (tap ** 2)
        y_bus[lv, lv] += y_t
        y_bus[h, lv] -= y_t / tap
        y_bus[lv, h] -= y_t / tap
        trafo_stamps.append((t_id, h, lv, y_t, tap, tr.s_mva, tr.loading_max_pct))

    p_spec = np.array([bus_p_inj_kw.get(b, 0.0) / (s_base_mva * 1000.0) for b in conn_buses], dtype=float)
    q_spec = np.array([bus_q_inj_kvar.get(b, 0.0) / (s_base_mva * 1000.0) for b in conn_buses], dtype=float)

    vm = np.full(n, slack_v_pu, dtype=float)
    va = np.zeros(n, dtype=float)
    G = y_bus.real
    B = y_bus.imag

    converged = False
    max_mismatch = float("inf")
    it_used = 0
    m = len(pq_indices)

    if m == 0:
        converged = True
        max_mismatch = 0.0
    else:
        for it in range(1, max_iter + 1):
            it_used = it
            v_c = vm * np.exp(1j * va)
            i_c = y_bus @ v_c
            s_c = v_c * np.conj(i_c)
            dp = p_spec[pq_indices] - s_c.real[pq_indices]
            dq = q_spec[pq_indices] - s_c.imag[pq_indices]
            mismatch = np.concatenate([dp, dq])
            max_mismatch = float(np.max(np.abs(mismatch)))
            if max_mismatch <= tol:
                converged = True
                break

            # Build analytical power-flow Jacobian J over PQ buses
            j11 = np.zeros((m, m), dtype=float)
            j12 = np.zeros((m, m), dtype=float)
            j21 = np.zeros((m, m), dtype=float)
            j22 = np.zeros((m, m), dtype=float)
            for a, i in enumerate(pq_indices):
                for b_loc, j in enumerate(pq_indices):
                    if i == j:
                        j11[a, b_loc] = -s_c.imag[i] - B[i, i] * (vm[i] ** 2)
                        j12[a, b_loc] = (s_c.real[i] / max(vm[i], 1e-6)) + G[i, i] * vm[i]
                        j21[a, b_loc] = s_c.real[i] - G[i, i] * (vm[i] ** 2)
                        j22[a, b_loc] = (s_c.imag[i] / max(vm[i], 1e-6)) - B[i, i] * vm[i]
                    else:
                        dth = va[i] - va[j]
                        j11[a, b_loc] = vm[i] * vm[j] * (G[i, j] * np.sin(dth) - B[i, j] * np.cos(dth))
                        j12[a, b_loc] = vm[i] * (G[i, j] * np.cos(dth) + B[i, j] * np.sin(dth))
                        j21[a, b_loc] = -vm[i] * vm[j] * (G[i, j] * np.cos(dth) + B[i, j] * np.sin(dth))
                        j22[a, b_loc] = vm[i] * (G[i, j] * np.sin(dth) - B[i, j] * np.cos(dth))
            J = np.block([[j11, j12], [j21, j22]])
            try:
                dx = np.linalg.solve(J, mismatch)
            except np.linalg.LinAlgError:
                break
            va[pq_indices] += dx[:m]
            vm[pq_indices] = np.clip(vm[pq_indices] + dx[m:], 0.3, 1.5)

    v_c = vm * np.exp(1j * va)
    s_calc = v_c * np.conj(y_bus @ v_c)
    slack_kw = float(s_calc.real[slack_i] * s_base_mva * 1000.0)
    slack_kvar = float(s_calc.imag[slack_i] * s_base_mva * 1000.0)

    # Branch currents & loadings
    line_loading: dict[str, float] = {l_id: 0.0 for l_id in network.lines}
    line_viols: list[dict[str, Any]] = []
    total_line_losses_kw = 0.0

    for l_id, u, v, y_s, y_sh, i_base_ka, i_max_ka in line_stamps:
        i_uv = y_s * (v_c[u] - v_c[v]) + y_sh * v_c[u]
        i_vu = y_s * (v_c[v] - v_c[u]) + y_sh * v_c[v]
        i_max_pu = max(abs(i_uv), abs(i_vu))
        load_pct = float((i_max_pu * i_base_ka) / max(i_max_ka, 1e-6) * 100.0)
        line_loading[l_id] = round(load_pct, 3)
        s_uv = v_c[u] * np.conj(i_uv)
        s_vu = v_c[v] * np.conj(i_vu)
        total_line_losses_kw += float((s_uv.real + s_vu.real) * s_base_mva * 1000.0)
        lim = network.lines[l_id].loading_max_pct
        if load_pct > lim:
            line_viols.append({"line_id": l_id, "loading_pct": round(load_pct, 3), "limit_pct": lim})

    trafo_loading: dict[str, float] = {t_id: 0.0 for t_id in network.transformers}
    trafo_viols: list[dict[str, Any]] = []
    total_trafo_losses_kw = 0.0

    for t_id, h, lv, y_t, tap, s_mva, lim in trafo_stamps:
        i_h = (v_c[h] / (tap ** 2) - v_c[lv] / tap) * y_t
        i_lv = (v_c[lv] - v_c[h] / tap) * y_t
        s_h = v_c[h] * np.conj(i_h) * s_base_mva
        s_lv = v_c[lv] * np.conj(i_lv) * s_base_mva
        s_flow_mva = max(abs(s_h), abs(s_lv))
        t_pct = float(s_flow_mva / max(s_mva, 1e-6) * 100.0)
        trafo_loading[t_id] = round(t_pct, 3)
        total_trafo_losses_kw += float((s_h.real + s_lv.real) * 1000.0)
        if t_pct > lim:
            trafo_viols.append({"trafo_id": t_id, "loading_pct": round(t_pct, 3), "limit_pct": lim})

    bus_v: dict[str, float] = {}
    bus_a: dict[str, float] = {}
    volt_viols: list[dict[str, Any]] = []
    for b_id, bus in network.buses.items():
        if b_id in b_idx:
            idx = b_idx[b_id]
            vp = float(vm[idx])
            bus_v[b_id] = round(vp, 5)
            bus_a[b_id] = round(float(np.rad2deg(va[idx])), 4)
            if vp < bus.vm_min_pu - 1e-6 or vp > bus.vm_max_pu + 1e-6:
                volt_viols.append({"bus_id": b_id, "v_pu": round(vp, 5), "min_pu": bus.vm_min_pu, "max_pu": bus.vm_max_pu})
        else:
            bus_v[b_id] = 0.0
            bus_a[b_id] = 0.0
            volt_viols.append({"bus_id": b_id, "v_pu": 0.0, "reason": "islanded_from_slack"})

    conn_vs = [bus_v[b] for b in conn_buses]
    return PowerFlowResult(
        converged=converged,
        iterations=it_used,
        max_mismatch_pu=round(max_mismatch, 10),
        bus_voltages_pu=bus_v,
        bus_angles_deg=bus_a,
        line_loading_pct=line_loading,
        trafo_loading_pct=trafo_loading,
        slack_import_kw=round(slack_kw, 4),
        slack_import_kvar=round(slack_kvar, 4),
        total_losses_kw=round(max(total_line_losses_kw + total_trafo_losses_kw, 0.0), 4),
        min_voltage_pu=round(min(conn_vs), 5) if conn_vs else 0.0,
        max_voltage_pu=round(max(conn_vs), 5) if conn_vs else 0.0,
        max_line_loading_pct=round(max(line_loading.values()) if line_loading else 0.0, 3),
        max_trafo_loading_pct=round(max(trafo_loading.values()) if trafo_loading else 0.0, 3),
        islanded_buses=topo.islanded_buses,
        voltage_violations=volt_viols,
        line_violations=line_viols,
        trafo_violations=trafo_viols,
    )
