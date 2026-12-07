import React, { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiFetch } from '../services/api';
import type { DTNetworkResponse, ScenarioItem } from '../types/gridguard';
import { Badge, KpiCard, LoadingState, NoticeBanner } from '../components/common/StatusUI';
import { SimBenchTopologySvg } from '../components/grid/SimBenchTopologySvg';

interface PFState {
  hour: number;
  demand_kw: number;
  solar_kw: number;
  wind_kw: number;
  converged: boolean;
  min_v_pu: number;
  max_v_pu: number;
  max_line_loading_pct: number;
  max_trafo_loading_pct: number;
  ac_losses_kw: number;
  bus_voltages_pu: Record<string, number>;
  line_loading_pct: Record<string, number>;
  trafo_loading_pct: Record<string, number>;
  islanded_buses: string[];
  is_radial: boolean;
}

export const DigitalTwinPage: React.FC = () => {
  const [network, setNetwork] = useState<DTNetworkResponse | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioItem[]>([]);
  const [scenarioId, setScenarioId] = useState('demand_spike');
  const [hour, setHour] = useState(19);
  const [simResult, setSimResult] = useState<{ normal_state: PFState; disturbed_state: PFState; scenario_summary: Record<string, unknown> } | null>(null);
  const [selected, setSelected] = useState<{ kind: string; id: string } | null>(null);
  const [viewState, setViewState] = useState<'disturbed' | 'normal'>('disturbed');
  const [loading, setLoading] = useState(true);
  const [simLoading, setSimLoading] = useState(false);

  const runSimulation = (scId: string, hr: number) => {
    setSimLoading(true);
    apiFetch<{ normal_state: PFState; disturbed_state: PFState; scenario_summary: Record<string, unknown> }>('/api/digital-twin/simulate', {
      method: 'POST',
      body: JSON.stringify({ scenario_id: scId, hour: hr }),
    })
      .then(setSimResult)
      .catch(() => {})
      .finally(() => setSimLoading(false));
  };

  useEffect(() => {
    Promise.all([
      apiFetch<DTNetworkResponse>('/api/digital-twin/network?subnet=LV1.101'),
      apiFetch<{ scenarios: ScenarioItem[] }>('/api/scenarios'),
    ])
      .then(([netData, scData]) => {
        setNetwork(netData);
        setScenarios(scData.scenarios || []);
        runSimulation('demand_spike', 19);
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingState label="Loading SimBench LV1.101 Digital Twin..." />;
  if (!network) return <NoticeBanner tone="danger" title="Network Unavailable" message="Failed loading Digital Twin topology." />;

  const activePF = viewState === 'disturbed' ? simResult?.disturbed_state : simResult?.normal_state;
  const activeSc = scenarios.find((s) => s.scenario_id === scenarioId);
  const s = network.network_summary;

  const busVoltageCompare = network.buses.map((b) => ({
    bus: b.bus_id.replace('LV1.101 ', '').replace('MV1.101 ', 'MV '),
    normal_pu: simResult?.normal_state.bus_voltages_pu[b.bus_id] ?? null,
    disturbed_pu: simResult?.disturbed_state.bus_voltages_pu[b.bus_id] ?? null,
  }));

  const inspectDetail = () => {
    if (!selected) return null;
    if (selected.kind === 'bus') {
      const bus = network.buses.find((b) => b.bus_id === selected.id);
      const loads = network.loads.filter((l) => l.bus_id === selected.id);
      const res = network.res_units.filter((r) => r.bus_id === selected.id);
      const stor = network.storage_units.filter((u) => u.bus_id === selected.id);
      const dies = network.diesel_units.filter((d) => d.bus_id === selected.id);
      return { bus, v_pu: activePF?.bus_voltages_pu[selected.id], loads, res, stor, dies };
    }
    if (selected.kind === 'line') {
      const line = network.lines.find((l) => l.line_id === selected.id);
      return { line, loading_pct: activePF?.line_loading_pct[selected.id] };
    }
    const trafo = network.transformers.find((t) => t.trafo_id === selected.id);
    return { trafo, loading_pct: activePF?.trafo_loading_pct[selected.id] };
  };

  const detail = inspectDetail();

  return (
    <div className="space-y-6">
      <NoticeBanner
        tone="info"
        title="Simulated Benchmark Topology Disclaimer (`SimBench LV1.101`)"
        message="SimBench LV1.101 is a 50 Hz German low-voltage distribution benchmark (15 consolidated buses, 13 lines, 1x 160 kVA 20/0.4 kV transformer). Node placement is topologically ordered and is NOT claimed to be real Indian geographic GPS layout."
      />

      {/* Network KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
        <KpiCard label="Buses / Lines" value={`${s.bus_count} / ${s.line_count}`} subtitle={`From ${network.topology.active_lines} active lines`} />
        <KpiCard label="Nominal Load" value={s.total_nominal_load_kw} unit="kW" subtitle={`${s.load_count} feeders`} />
        <KpiCard label="PV + Wind Cap" value={`${s.total_installed_solar_kw} / ${s.total_installed_wind_kw}`} unit="kW" subtitle={`${s.res_count} RES assets`} />
        <KpiCard label="SOH-Adjusted BESS" value={s.total_storage_effective_kwh} unit="kWh" subtitle={`Nominal ${s.total_storage_nominal_kwh} kWh · ${s.total_storage_power_kw} kW`} />
        <KpiCard label="CAT C7.1 Diesel" value={s.total_diesel_kw} unit="kW" subtitle="Validated v5.2 backup" />
        <KpiCard
          label="Peak Trafo Loading"
          value={activePF ? activePF.max_trafo_loading_pct.toFixed(2) : null}
          unit="%"
          badge={activePF ? <Badge tone={activePF.max_trafo_loading_pct > 100 ? 'danger' : 'success'}>{activePF.max_trafo_loading_pct > 100 ? 'Overload' : 'Within 160 kVA'}</Badge> : undefined}
        />
      </div>

      {/* Simulation Controls */}
      <div className="gg-card p-4 flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Scenario Stress Condition</label>
            <select
              value={scenarioId}
              onChange={(e) => setScenarioId(e.target.value)}
              className="rounded-lg border gg-border gg-panel px-3 py-2 text-sm"
            >
              {scenarios.map((sc) => (
                <option key={sc.scenario_id} value={sc.scenario_id}>
                  {sc.scenario_id} ({sc.scenario_type})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Target Hour ({hour}:00)</label>
            <input type="range" min={0} max={23} value={hour} onChange={(e) => setHour(Number(e.target.value))} className="w-36" />
          </div>
          <button
            type="button"
            disabled={simLoading}
            onClick={() => runSimulation(scenarioId, hour)}
            className="px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-semibold hover:bg-sky-500 disabled:opacity-50"
          >
            {simLoading ? 'Solving AC Power Flow...' : 'Run AC Power Flow'}
          </button>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setViewState('normal')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold border ${viewState === 'normal' ? 'bg-emerald-500/20 border-emerald-500/40 text-emerald-400' : 'gg-border gg-muted'}`}
          >
            Normal State
          </button>
          <button
            type="button"
            onClick={() => setViewState('disturbed')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold border ${viewState === 'disturbed' ? 'bg-amber-500/20 border-amber-500/40 text-amber-400' : 'gg-border gg-muted'}`}
          >
            Disturbed State ({scenarioId})
          </button>
        </div>
      </div>

      {/* Topology Map + Component Inspector */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="gg-card p-4 xl:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Interactive Network Topology (`SimBench LV1.101`)</h3>
            {activePF && (
              <div className="flex items-center gap-2 text-xs">
                <Badge tone={activePF.converged ? 'success' : 'danger'}>AC NR: {activePF.converged ? 'Converged' : 'Diverged'}</Badge>
                <Badge tone={activePF.islanded_buses.length > 0 ? 'danger' : 'success'}>
                  Islanded: {activePF.islanded_buses.length} buses
                </Badge>
              </div>
            )}
          </div>
          <SimBenchTopologySvg
            network={network}
            busVoltages={activePF?.bus_voltages_pu}
            lineLoading={activePF?.line_loading_pct}
            trafoLoading={activePF?.trafo_loading_pct}
            islandedBuses={activePF?.islanded_buses}
            outageLines={viewState === 'disturbed' ? activeSc?.parameters.outage_lines || [] : []}
            selectedId={selected?.id ?? null}
            onSelectComponent={(kind, id) => setSelected({ kind, id })}
          />
          <p className="text-xs gg-muted">Click any bus, distribution line, or substation transformer to inspect ratings, loading %, and attached DER assets.</p>
        </div>

        <div className="gg-card p-4 space-y-4">
          <h3 className="text-sm font-semibold">Component & Operating State Inspector</h3>
          {!selected ? (
            <p className="text-xs gg-muted">Select any node or branch on the network schematic to view detailed ratings & power-flow telemetry.</p>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="gg-panel p-3">
                <div className="font-semibold text-sm">{selected.id}</div>
                <div className="gg-muted uppercase mt-0.5">{selected.kind}</div>
              </div>
              <pre className="gg-panel p-3 overflow-x-auto font-mono text-[11px] leading-relaxed">
                {JSON.stringify(detail, null, 2)}
              </pre>
            </div>
          )}

          {simResult && (
            <div className="border-t gg-border pt-3 space-y-2 text-xs">
              <div className="font-semibold">Normal vs. Disturbed Summary (Hour {simResult.normal_state.hour}:00)</div>
              <div className="grid grid-cols-2 gap-2">
                <div className="gg-panel p-2">
                  <div className="gg-muted">Normal Min V</div>
                  <div className="font-mono font-bold">{simResult.normal_state.min_v_pu.toFixed(4)} pu</div>
                </div>
                <div className="gg-panel p-2">
                  <div className="gg-muted">Disturbed Min V</div>
                  <div className="font-mono font-bold">{simResult.disturbed_state.min_v_pu.toFixed(4)} pu</div>
                </div>
                <div className="gg-panel p-2">
                  <div className="gg-muted">Normal AC Losses</div>
                  <div className="font-mono font-bold">{simResult.normal_state.ac_losses_kw.toFixed(2)} kW</div>
                </div>
                <div className="gg-panel p-2">
                  <div className="gg-muted">Disturbed AC Losses</div>
                  <div className="font-mono font-bold">{simResult.disturbed_state.ac_losses_kw.toFixed(2)} kW</div>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Bus Voltage Profile Comparison */}
      <div className="gg-card p-4">
        <h3 className="text-sm font-semibold mb-3">Bus Voltage Profile Comparison: Normal vs. Disturbed (pu, Limits 0.90 – 1.10)</h3>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={busVoltageCompare}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
              <XAxis dataKey="bus" tick={{ fontSize: 10 }} />
              <YAxis domain={[0, 1.1]} tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="normal_pu" name="Normal (pu)" fill="#10b981" />
              <Bar dataKey="disturbed_pu" name="Disturbed (pu)" fill="#f59e0b" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
};
