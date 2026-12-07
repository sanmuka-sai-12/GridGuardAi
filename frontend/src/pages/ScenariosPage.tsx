import React, { useEffect, useState } from 'react';
import { Play, Plus } from 'lucide-react';
import { apiFetch } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import type { ScenarioItem } from '../types/gridguard';
import { Badge, KpiCard, LoadingState, NoticeBanner } from '../components/common/StatusUI';

export const ScenariosPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const [scenarios, setScenarios] = useState<ScenarioItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState('demand_spike');
  const [simResult, setSimResult] = useState<Record<string, unknown> | null>(null);
  const [running, setRunning] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  // Custom Scenario Builder state matching ScenarioCreateRequest cleanly
  const [newId, setNewId] = useState('custom_monsoon_stress');
  const [newType, setNewType] = useState('compound_emergency');
  const [desc, setDesc] = useState('Custom operator contingency stress scenario');
  const [demMult, setDemMult] = useState(1.25);
  const [solMult, setSolMult] = useState(0.4);
  const [wndMult, setWndMult] = useState(0.8);
  const [bessAvail, setBessAvail] = useState(true);
  const [dieselCap, setDieselCap] = useState(0.8);
  const [gridAvail, setGridAvail] = useState(true);
  const [outageLine, setOutageLine] = useState('');
  const [startHr, setStartHr] = useState(8);
  const [endHr, setEndHr] = useState(20);

  const loadScenarios = () => {
    setLoading(true);
    apiFetch<{ scenarios: ScenarioItem[] }>('/api/scenarios')
      .then((r) => setScenarios(r.scenarios || []))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadScenarios();
  }, []);

  const handleRunCompare = async (scId: string) => {
    setRunning(true);
    setMsg(null);
    try {
      const res = await apiFetch<Record<string, unknown>>('/api/digital-twin/simulate', {
        method: 'POST',
        body: JSON.stringify({ scenario_id: scId, hour: 19 }),
      });
      setSimResult(res);
      setSelectedId(scId);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Simulation failed');
    } finally {
      setRunning(false);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiFetch('/api/scenarios', {
        method: 'POST',
        body: JSON.stringify({
          scenario_id: newId,
          scenario_type: newType,
          description: desc,
          subnet: 'LV1.101',
          demand_multiplier: demMult,
          solar_multiplier: solMult,
          wind_multiplier: wndMult,
          battery_available: bessAvail,
          diesel_cap_ratio: dieselCap,
          grid_available: gridAvail,
          outage_lines: outageLine ? [outageLine] : [],
          disturbance_start_hour: startHr,
          disturbance_end_hour: endHr,
        }),
      });
      setMsg(`Saved scenario '${newId}' to PostgreSQL gridguard.scenarios.`);
      loadScenarios();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : 'Failed saving scenario');
    }
  };

  if (loading) return <LoadingState label="Loading scenarios from PostgreSQL..." />;

  const norm = simResult?.normal_state as Record<string, unknown> | undefined;
  const dist = simResult?.disturbed_state as Record<string, unknown> | undefined;

  return (
    <div className="space-y-6">
      {msg && <NoticeBanner tone="info" title="Scenario Action" message={msg} />}

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Scenario Catalog */}
        <div className="gg-card p-4 xl:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Built-In & Persisted Scenarios ({scenarios.length})</h2>
            <span className="text-xs gg-muted">Select & run hour-19 AC PF normal vs. disturbed comparison</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="gg-muted border-b gg-border">
                <tr>
                  <th className="py-2 pr-2">Scenario ID</th>
                  <th className="py-2 pr-2">Type</th>
                  <th className="py-2 pr-2">Window</th>
                  <th className="py-2 pr-2">Mult (D / S / W)</th>
                  <th className="py-2 pr-2">Assets (BESS / CAT / Grid)</th>
                  <th className="py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y gg-border">
                {scenarios.map((s) => {
                  const p = s.parameters;
                  return (
                    <tr key={s.scenario_id} className={selectedId === s.scenario_id ? 'bg-sky-500/10' : ''}>
                      <td className="py-2 pr-2 font-mono font-medium">{s.scenario_id}</td>
                      <td className="py-2 pr-2">{s.scenario_type}</td>
                      <td className="py-2 pr-2 font-mono">
                        [{p.disturbance_start_hour}..{p.disturbance_end_hour})
                      </td>
                      <td className="py-2 pr-2 font-mono">
                        {p.demand_multiplier}x / {p.solar_multiplier}x / {p.wind_multiplier}x
                      </td>
                      <td className="py-2 pr-2">
                        <Badge tone={p.battery_available ? 'success' : 'danger'}>BESS:{p.battery_available ? 'ON' : 'OFF'}</Badge>{' '}
                        <Badge tone={p.diesel_cap_ratio > 0 ? 'info' : 'danger'}>CAT:{Math.round(p.diesel_cap_ratio * 100)}%</Badge>{' '}
                        <Badge tone={p.grid_available ? 'success' : 'danger'}>Grid:{p.grid_available ? 'ON' : 'OFF'}</Badge>
                      </td>
                      <td className="py-2">
                        <button
                          type="button"
                          disabled={running}
                          onClick={() => handleRunCompare(s.scenario_id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-sky-600 text-white hover:bg-sky-500 disabled:opacity-50"
                        >
                          <Play className="w-3 h-3" /> Run
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        {/* Create Custom Scenario */}
        <div className="gg-card p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Create Disturbance Scenario</h2>
            {!hasPermission('run_scenarios') && <Badge tone="warning">Operator Sign-In Recommended</Badge>}
          </div>
          <form onSubmit={handleCreate} className="space-y-2.5 text-xs">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block gg-muted mb-1">Scenario ID</label>
                <input required value={newId} onChange={(e) => setNewId(e.target.value)} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block gg-muted mb-1">Category</label>
                <input value={newType} onChange={(e) => setNewType(e.target.value)} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5" />
              </div>
            </div>
            <div>
              <label className="block gg-muted mb-1">Description</label>
              <input value={desc} onChange={(e) => setDesc(e.target.value)} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5" />
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block gg-muted mb-1">Demand x</label>
                <input type="number" step="0.05" min="0" max="5" value={demMult} onChange={(e) => setDemMult(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block gg-muted mb-1">Solar x</label>
                <input type="number" step="0.05" min="0" max="2" value={solMult} onChange={(e) => setSolMult(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block gg-muted mb-1">Wind x</label>
                <input type="number" step="0.05" min="0" max="2" value={wndMult} onChange={(e) => setWndMult(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2 py-1.5 font-mono" />
              </div>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="block gg-muted mb-1">Start Hour</label>
                <input type="number" min={0} max={23} value={startHr} onChange={(e) => setStartHr(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block gg-muted mb-1">End Hour</label>
                <input type="number" min={1} max={24} value={endHr} onChange={(e) => setEndHr(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2 py-1.5 font-mono" />
              </div>
              <div>
                <label className="block gg-muted mb-1">Diesel Cap</label>
                <input type="number" step="0.1" min="0" max="1" value={dieselCap} onChange={(e) => setDieselCap(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2 py-1.5 font-mono" />
              </div>
            </div>
            <div>
              <label className="block gg-muted mb-1">Optional Outage Line ID</label>
              <select value={outageLine} onChange={(e) => setOutageLine(e.target.value)} className="w-full rounded border gg-border gg-panel px-2 py-1.5">
                <option value="">None (all 13 lines in service)</option>
                <option value="LV1.101 Line 10">LV1.101 Line 10 (islands Bus 1)</option>
                <option value="LV1.101 Line 5">LV1.101 Line 5</option>
              </select>
            </div>
            <div className="flex items-center gap-4 pt-1">
              <label className="inline-flex items-center gap-1.5">
                <input type="checkbox" checked={bessAvail} onChange={(e) => setBessAvail(e.target.checked)} /> BESS Available
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input type="checkbox" checked={gridAvail} onChange={(e) => setGridAvail(e.target.checked)} /> Upstream Grid ON
              </label>
            </div>
            <button type="submit" className="w-full inline-flex items-center justify-center gap-1.5 py-2 rounded-lg bg-sky-600 text-white font-semibold hover:bg-sky-500">
              <Plus className="w-4 h-4" /> Persist Scenario
            </button>
          </form>
        </div>
      </div>

      {/* Comparison Results */}
      {norm && dist && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <KpiCard label="Normal Demand -> Disturbed" value={`${Number(norm.demand_kw).toFixed(1)} -> ${Number(dist.demand_kw).toFixed(1)}`} unit="kW" subtitle={`Hour ${norm.hour}:00`} />
          <KpiCard label="Normal Trafo -> Disturbed" value={`${Number(norm.max_trafo_loading_pct).toFixed(1)}% -> ${Number(dist.max_trafo_loading_pct).toFixed(1)}%`} badge={<Badge tone={Number(dist.max_trafo_loading_pct) > 100 ? 'danger' : 'success'}>{Number(dist.max_trafo_loading_pct) > 100 ? 'Thermal Overload' : 'Safe'}</Badge>} />
          <KpiCard label="Disturbed Min Voltage" value={Number(dist.min_v_pu).toFixed(4)} unit="pu" subtitle="Limits: 0.90 .. 1.10 pu" />
          <KpiCard label="Islanded Buses" value={(dist.islanded_buses as string[]).length} subtitle={(dist.islanded_buses as string[]).join(', ') || 'Fully energized'} />
        </div>
      )}
    </div>
  );
};
