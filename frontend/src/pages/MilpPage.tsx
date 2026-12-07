import React, { useEffect, useState } from 'react';
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Download, Play } from 'lucide-react';
import { apiFetch, downloadReportExport } from '../services/api';
import { pollJobUntilDone, useAuth } from '../hooks/useAuth';
import type { ScenarioItem } from '../types/gridguard';
import { Badge, KpiCard, NoticeBanner } from '../components/common/StatusUI';

const MILP_MODES = [
  'baseline_economic',
  'renewable_priority',
  'battery_supported',
  'diesel_supported',
  'emergency_resilience',
  'critical_load_preservation',
];

export const MilpPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const [scenarios, setScenarios] = useState<ScenarioItem[]>([]);
  const [scenarioId, setScenarioId] = useState('demand_spike');
  const [mode, setMode] = useState('emergency_resilience');
  const [horizon, setHorizon] = useState(24);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [jobNote, setJobNote] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<{ scenarios: ScenarioItem[] }>('/api/scenarios')
      .then((r) => setScenarios(r.scenarios || []))
      .catch(() => {});
  }, []);

  const executeMilp = async () => {
    setRunning(true);
    setErr(null);
    setJobNote(null);
    try {
      if (hasPermission('run_optimization')) {
        // Non-blocking async job path for authenticated Operators/Administrators
        const job = await apiFetch<{ job_id: string }>('/api/jobs/milp', {
          method: 'POST',
          body: JSON.stringify({ scenario_id: scenarioId, mode, horizon_hours: horizon, allow_fallback: true }),
        });
        setJobNote(`Queued async MILP job ${job.job_id}...`);
        const done = await pollJobUntilDone(job.job_id, (j) => setJobNote(`Job ${j.job_id}: ${j.status}`));
        if (done.status === 'failed' || !done.result_id) {
          throw new Error(done.error_message || 'MILP job failed.');
        }
        const runRow = await apiFetch<Record<string, unknown>>(`/api/optimization/${done.result_id}`);
        const valRow = await apiFetch<Record<string, unknown>>(`/api/optimization/${done.result_id}/validation`);
        const schedJson = (runRow.schedule || {}) as Record<string, unknown>;
        setResult({
          run_id: done.result_id,
          is_optimal: schedJson.is_optimal,
          is_feasible: runRow.feasible,
          grid_feasible: (valRow.validation as Record<string, unknown> | undefined)?.grid_feasible === true,
          objective_value: runRow.objective_value,
          solve_time_seconds: runRow.solve_time_seconds,
          termination_condition: schedJson.termination_condition,
          fallback_used: schedJson.fallback_used,
          cost_breakdown: schedJson.cost_breakdown,
          kpis: schedJson.kpis,
          hourly_schedule: schedJson.hourly_schedule,
          validation: valRow.validation,
        });
      } else {
        const res = await apiFetch<Record<string, unknown>>('/api/optimization/run', {
          method: 'POST',
          body: JSON.stringify({ scenario_id: scenarioId, mode, horizon_hours: horizon, allow_fallback: true }),
        });
        setResult(res);
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'MILP solve error');
    } finally {
      setRunning(false);
    }
  };

  const sched = (result?.hourly_schedule || []) as Array<Record<string, number | string>>;
  const val = (result?.validation || {}) as Record<string, unknown>;
  const kpis = (result?.kpis || {}) as Record<string, number>;
  const costBreak = (result?.cost_breakdown || {}) as Record<string, number>;

  const costEntries = Object.entries(costBreak).map(([k, v]) => ({ item: k.replace(/_/g, ' '), amount: v }));

  return (
    <div className="space-y-6">
      <div className="gg-card p-4 flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Scenario</label>
            <select value={scenarioId} onChange={(e) => setScenarioId(e.target.value)} className="rounded-lg border gg-border gg-panel px-3 py-2 text-sm">
              {scenarios.map((s) => (
                <option key={s.scenario_id} value={s.scenario_id}>
                  {s.scenario_id}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">MILP Dispatch Mode (6 Validated Modes)</label>
            <select value={mode} onChange={(e) => setMode(e.target.value)} className="rounded-lg border gg-border gg-panel px-3 py-2 text-sm">
              {MILP_MODES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Horizon ({horizon}h)</label>
            <input type="number" min={6} max={168} step={6} value={horizon} onChange={(e) => setHorizon(Number(e.target.value))} className="w-20 rounded-lg border gg-border gg-panel px-2.5 py-2 text-sm font-mono" />
          </div>
          <button
            type="button"
            disabled={running}
            onClick={executeMilp}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-semibold hover:bg-sky-500 disabled:opacity-50"
          >
            <Play className="w-4 h-4" />
            {running ? 'Running Pyomo + HiGHS...' : 'Execute Classical MILP'}
          </button>
        </div>

        {result?.run_id !== undefined && (
          <div className="flex items-center gap-2">
            {(['csv', 'xlsx', 'pdf'] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() => downloadReportExport('milp', fmt, result.run_id as number).catch((e) => setErr(e.message))}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border gg-border text-xs font-semibold uppercase hover:bg-slate-500/10"
              >
                <Download className="w-3.5 h-3.5" /> {fmt}
              </button>
            ))}
          </div>
        )}
      </div>

      {jobNote && <NoticeBanner tone="info" title="Background Job Queue" message={jobNote} />}
      {err && <NoticeBanner tone="danger" title="MILP Notice" message={err} />}

      {result && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
            <KpiCard
              label="Solver Termination"
              value={result.is_optimal ? 'OPTIMAL' : result.is_feasible ? 'FEASIBLE (Non-Optimal)' : 'INFEASIBLE'}
              subtitle={String(result.termination_condition)}
              badge={<Badge tone={result.is_optimal ? 'success' : result.is_feasible ? 'warning' : 'danger'}>{result.fallback_used ? 'Fallback' : 'HiGHS Direct'}</Badge>}
            />
            <KpiCard label="Total Operating Cost" value={result.objective_value !== null ? Number(result.objective_value).toFixed(2) : null} unit="currency" subtitle="Configurable TOU assumptions" />
            <KpiCard
              label="AC PF Validation"
              value={String(val.validation_status || (result.grid_feasible ? 'VALIDATED_FEASIBLE' : 'VIOLATIONS'))}
              badge={<Badge tone={result.grid_feasible ? 'success' : 'danger'}>{result.grid_feasible ? 'All 24h Valid' : 'Grid Violations'}</Badge>}
            />
            <KpiCard label="Max Trafo / Min V" value={`${val.max_trafo_loading_pct ?? 'N/A'}%`} subtitle={`Min V: ${val.min_bus_voltage_pu ?? 'N/A'} pu`} />
            <KpiCard label="Critical Served" value={`${kpis.critical_served_pct ?? val.critical_load_served_pct ?? 100}%`} subtitle={`Unserved: ${val.unserved_energy_kwh ?? 0} kWh`} />
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
            <div className="gg-card p-4 xl:col-span-2">
              <h3 className="text-sm font-semibold mb-3">Optimal 24-Hour Dispatch Schedule (`kW`)</h3>
              <div className="h-80">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={sched}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                    <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Area type="monotone" dataKey="solar_used_kw" stackId="s" name="Solar (kW)" fill="#f59e0b" stroke="#f59e0b" fillOpacity={0.6} />
                    <Area type="monotone" dataKey="wind_used_kw" stackId="s" name="Wind (kW)" fill="#06b6d4" stroke="#06b6d4" fillOpacity={0.6} />
                    <Area type="monotone" dataKey="bess_discharge_kw" stackId="s" name="BESS Discharge (kW)" fill="#10b981" stroke="#10b981" fillOpacity={0.6} />
                    <Area type="monotone" dataKey="diesel_kw" stackId="s" name="Diesel CAT C7.1 (kW)" fill="#ef4444" stroke="#ef4444" fillOpacity={0.6} />
                    <Area type="monotone" dataKey="grid_import_kw" stackId="s" name="Grid Import (kW)" fill="#6366f1" stroke="#6366f1" fillOpacity={0.5} />
                    <Line type="monotone" dataKey="demand_kw" name="Demand (kW)" stroke="#ffffff" strokeWidth={2} dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="gg-card p-4 space-y-4">
              <h3 className="text-sm font-semibold">Operational BESS `SOC(t)` Trajectory (`kWh`)</h3>
              <p className="text-xs gg-muted">Independent dynamic operational state (distinct from ML SOH `94.84%`)</p>
              <div className="h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={sched}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                    <XAxis dataKey="hour" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="soc_total_kwh" name="Operational SOC (kWh)" stroke="#10b981" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <h4 className="text-xs font-semibold uppercase gg-muted pt-2">Objective Cost Breakdown</h4>
              <div className="h-32">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={costEntries} layout="vertical">
                    <XAxis type="number" tick={{ fontSize: 10 }} />
                    <YAxis type="category" dataKey="item" width={110} tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Bar dataKey="amount" fill="#0ea5e9" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
