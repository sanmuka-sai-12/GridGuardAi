import React, { useMemo } from 'react';
import type { DTNetworkResponse } from '../../types/gridguard';

interface Props {
  network: DTNetworkResponse;
  busVoltages?: Record<string, number>;
  lineLoading?: Record<string, number>;
  trafoLoading?: Record<string, number>;
  islandedBuses?: string[];
  outageLines?: string[];
  selectedId: string | null;
  onSelectComponent: (kind: 'bus' | 'line' | 'trafo', id: string) => void;
}

/**
 * Deterministic radial layout SVG visualization of SimBench LV1.101 actual electrical topology.
 * Note: Graph node spacing is derived deterministically from BFS depth / radial branches,
 * never claiming invented real-world geographic GPS coordinates.
 */
export const SimBenchTopologySvg: React.FC<Props> = ({
  network,
  busVoltages = {},
  lineLoading = {},
  trafoLoading = {},
  islandedBuses = [],
  outageLines = [],
  selectedId,
  onSelectComponent,
}) => {
  const positions = useMemo(() => {
    const buses = network.buses;
    const slack = network.network_summary.slack_bus_id;
    const adj: Record<string, string[]> = {};
    buses.forEach((b) => {
      adj[b.bus_id] = [];
    });
    network.transformers.forEach((t) => {
      adj[t.hv_bus]?.push(t.lv_bus);
      adj[t.lv_bus]?.push(t.hv_bus);
    });
    network.lines.forEach((l) => {
      adj[l.from_bus]?.push(l.to_bus);
      adj[l.to_bus]?.push(l.from_bus);
    });

    // Deterministic BFS layering starting from slack bus
    const depth: Record<string, number> = { [slack]: 0 };
    const queue = [slack];
    while (queue.length > 0) {
      const cur = queue.shift()!;
      for (const nxt of adj[cur] || []) {
        if (depth[nxt] === undefined) {
          depth[nxt] = depth[cur] + 1;
          queue.push(nxt);
        }
      }
    }
    buses.forEach((b) => {
      if (depth[b.bus_id] === undefined) depth[b.bus_id] = 6;
    });

    const layers: Record<number, string[]> = {};
    Object.entries(depth).forEach(([bid, d]) => {
      if (!layers[d]) layers[d] = [];
      layers[d].push(bid);
    });
    Object.values(layers).forEach((arr) => arr.sort());

    const coords: Record<string, { x: number; y: number }> = {};
    const maxD = Math.max(...Object.keys(layers).map(Number), 1);
    Object.entries(layers).forEach(([dStr, ids]) => {
      const d = Number(dStr);
      const y = 52 + (d / maxD) * 356;
      const count = ids.length;
      ids.forEach((bid, idx) => {
        const x = count === 1 ? 410 : 80 + ((idx + 0.5) / count) * 660;
        coords[bid] = { x, y };
      });
    });
    return coords;
  }, [network]);

  return (
    <div className="w-full overflow-x-auto">
      <svg viewBox="0 0 820 450" className="w-full h-auto min-w-[600px] rounded-lg border gg-border bg-slate-950/5 dark:bg-slate-950/60">
        {/* Transformer links */}
        {network.transformers.map((t) => {
          const a = positions[t.hv_bus];
          const b = positions[t.lv_bus];
          if (!a || !b) return null;
          const loadPct = trafoLoading[t.trafo_id] ?? 0;
          const stroke = loadPct > 100 ? '#f43f5e' : loadPct > 85 ? '#f59e0b' : '#38bdf8';
          const isSel = selectedId === t.trafo_id;
          return (
            <g key={t.trafo_id} className="cursor-pointer" onClick={() => onSelectComponent('trafo', t.trafo_id)}>
              <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={stroke} strokeWidth={isSel ? 5 : 3.5} strokeDasharray="6 3" />
              <circle cx={(a.x + b.x) / 2} cy={(a.y + b.y) / 2} r={11} fill="#0f172a" stroke={stroke} strokeWidth={2} />
              <text x={(a.x + b.x) / 2 + 16} y={(a.y + b.y) / 2 + 4} fontSize="11" fill="#38bdf8" fontWeight="600">
                {t.trafo_id.replace('MV1.101-LV1.101-', '')} ({loadPct ? `${loadPct.toFixed(1)}%` : `${(t.s_mva * 1000).toFixed(0)}kVA`})
              </text>
            </g>
          );
        })}

        {/* Distribution Lines */}
        {network.lines.map((l) => {
          const a = positions[l.from_bus];
          const b = positions[l.to_bus];
          if (!a || !b) return null;
          const isOut = !l.in_service || outageLines.includes(l.line_id);
          const lPct = lineLoading[l.line_id] ?? 0;
          const stroke = isOut ? '#f43f5e' : lPct > 100 ? '#f43f5e' : lPct > 75 ? '#f59e0b' : '#64748b';
          const isSel = selectedId === l.line_id;
          return (
            <g key={l.line_id} className="cursor-pointer" onClick={() => onSelectComponent('line', l.line_id)}>
              <line
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                stroke={stroke}
                strokeWidth={isSel ? 4.5 : 2.5}
                strokeDasharray={isOut ? '5 5' : undefined}
              />
              <text x={(a.x + b.x) / 2 + 6} y={(a.y + b.y) / 2 - 4} fontSize="9.5" fill={isOut ? '#f43f5e' : '#94a3b8'}>
                {l.line_id.replace('LV1.101 ', '')}{lPct ? ` (${lPct.toFixed(0)}%)` : ''}
              </text>
            </g>
          );
        })}

        {/* Buses & attached asset markers */}
        {network.buses.map((b) => {
          const p = positions[b.bus_id];
          if (!p) return null;
          const isIsland = islandedBuses.includes(b.bus_id);
          const v = busVoltages[b.bus_id];
          const vBad = v !== undefined && (v < b.vm_min_pu || v > b.vm_max_pu || v === 0);
          const fill = b.is_slack ? '#0284c7' : isIsland || vBad ? '#e11d48' : '#10b981';
          const isSel = selectedId === b.bus_id;
          const shortName = b.bus_id.replace('LV1.101 ', '').replace('MV1.101 ', 'MV ');
          const hasRes = network.res_units.some((r) => r.bus_id === b.bus_id);
          const hasBess = network.storage_units.some((s) => s.bus_id === b.bus_id);
          const hasDiesel = network.diesel_units.some((d) => d.bus_id === b.bus_id);

          return (
            <g key={b.bus_id} className="cursor-pointer" onClick={() => onSelectComponent('bus', b.bus_id)}>
              <circle
                cx={p.x}
                cy={p.y}
                r={b.is_slack ? 14 : 10}
                fill={fill}
                stroke={isSel ? '#facc15' : '#ffffff'}
                strokeWidth={isSel ? 3.5 : 1.8}
              />
              <text x={p.x} y={p.y + 23} textAnchor="middle" fontSize="10.5" fontWeight="600" fill="currentColor">
                {shortName}
              </text>
              {v !== undefined && (
                <text x={p.x} y={p.y + 34} textAnchor="middle" fontSize="9.5" fill={vBad ? '#f43f5e' : '#94a3b8'}>
                  {v.toFixed(3)} pu
                </text>
              )}
              {(hasRes || hasBess || hasDiesel) && (
                <text x={p.x} y={p.y - 14} textAnchor="middle" fontSize="9" fill="#facc15">
                  {[hasRes ? 'PV/W' : '', hasBess ? 'BESS' : '', hasDiesel ? 'CAT' : ''].filter(Boolean).join('+')}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
};
