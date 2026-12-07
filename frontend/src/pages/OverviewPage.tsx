import React, { useEffect, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch } from '../services/api';
import type { ForecastResponse, NavTabId } from '../types/gridguard';
import { Badge, KpiCard, LoadingState, NoticeBanner } from '../components/common/StatusUI';

export const OverviewPage: React.FC<{ onNavigate: (t: NavTabId) => void }> = ({ onNavigate }) => {
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [demandFc, setDemandFc] = useState<ForecastResponse | null>(null);
  const [solarFc, setSolarFc] = useState<ForecastResponse | null>(null);
  const [windFc, setWindFc] = useState<ForecastResponse | null>(null);
  const [sohFc, setSohFc] = useState<ForecastResponse | null>(null);
  const [experiments, setExperiments] = useState<Array<Record<string, unknown>>>([]);
  const [milpRuns, setMilpRuns] = useState<Array<Record<string, unknown>>>([]);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<Record<string, unknown>>('/api/monitoring/health'),
      apiFetch<ForecastResponse>('/api/ml/forecast/demand_nldc_hourly?horizon=24&offset=0'),
      apiFetch<ForecastResponse>('/api/ml/forecast/solar_generation_hourly?horizon=24&offset=0'),
      apiFetch<ForecastResponse>('/api/ml/forecast/wind_generation_hourly?horizon=24&offset=0'),
      apiFetch<ForecastResponse>('/api/ml/soh?limit=10'),
      apiFetch<{ items: Array<Record<string, unknown>> }>('/api/experiments?page=1&page_size=6'),
      apiFetch<{ runs: Array<Record<string, unknown>> }>('/api/optimization/runs?limit=5'),
    ])
      .then(([h, d, s, w, soh, exp, mr]) => {
        if (!active) return;
        setHealth(h);
        setDemandFc(d);
        setSolarFc(s);
        setWindFc(w);
        setSohFc(soh);
        setExperiments(exp.items || []);
        setMilpRuns(mr.runs || []);
      })
      .catch((e) => {
        if (active) setErr(e instanceof Error ? e.message : 'Failed loading overview');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) return <LoadingState label="Loading ML forecasts, Digital Twin & optimization telemetry..." />;
  if (err) return <NoticeBanner tone="danger" title="Overview Unavailable" message={err} />;

  const d0 = demandFc?.series[demandFc.series.length - 1];
  const s0 = solarFc?.series[solarFc.series.length - 1];
  const w0 = windFc?.series[windFc.series.length - 1];
  const soh0 = sohFc?.series[0];
  const renTotal =
    s0 && w0 ? Number(((s0.prediction || 0) + (w0.prediction || 0)).toFixed(2)) : null;

  const mergedHorizon = (demandFc?.series || []).map((pt, i) => ({
    ts: pt.timestamp.slice(11, 16) || pt.timestamp,
    demand_mw: pt.prediction,
    demand_actual_mw: pt.actual,
    solar_mw: solarFc?.series[i]?.prediction ?? 0,
    wind_mw: windFc?.series[i]?.prediction ?? 0,
    renewable_mw: Number(((solarFc?.series[i]?.prediction ?? 0) + (windFc?.series[i]?.prediction ?? 0)).toFixed(2)),
  }));

  const services = (health?.services || {}) as Record<string, string>;

  return (
    <div className="space-y-6">
      <NoticeBanner
        tone="info"
        title="Verified Batch ML Test-Split Predictions & Simulation Telemetry"
        message="Forecast values below are generated live by verified M0-M11 LightGBM/RandomForest models on India NLDC/Solar/Wind chronological test splits (not SCADA live streams). Battery SOH (%) is strictly distinct from MILP hourly operational SOC(t)."
      />

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard
          label="Forecast Demand (P50)"
          value={d0 ? d0.prediction.toLocaleString() : null}
          unit="MW"
          subtitle={d0 ? `NLDC Test Split @ ${d0.timestamp}` : 'Unavailable'}
          badge={<Badge tone="info">Predicted</Badge>}
        />
        <KpiCard
          label="Solar Generation (P50)"
          value={s0 ? s0.prediction.toLocaleString() : null}
          unit="MW"
          subtitle={s0 ? `Model ${solarFc?.model_name} @ ${s0.timestamp}` : 'Unavailable'}
          badge={<Badge tone="warning">Predicted</Badge>}
        />
        <KpiCard
          label="Wind + Renewable Total"
          value={renTotal !== null ? renTotal.toLocaleString() : null}
          unit="MW"
          subtitle={w0 ? `Wind: ${w0.prediction.toLocaleString()} MW @ ${w0.timestamp}` : 'Unavailable'}
          badge={<Badge tone="success">Derived Total</Badge>}
        />
        <KpiCard
          label="Predicted Battery SOH"
          value={soh0 ? soh0.prediction.toFixed(2) : null}
          unit="%"
          subtitle={soh0 ? `NASA RW11 test @ ${soh0.timestamp} (Not operational SOC)` : 'Unavailable'}
          badge={<Badge tone="neutral">Health Index</Badge>}
        />
      </div>

      {/* System Service Status Cards */}
      <div className="gg-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <h2 className="text-sm font-semibold uppercase tracking-wider gg-muted">Subsystem Service Readiness</h2>
          <span className="text-xs gg-muted">Checked UTC: {String(health?.timestamp_utc || 'Unavailable')}</span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5 text-xs">
          {Object.entries(services).map(([k, v]) => {
            const good = /healthy|connected|verified|ready|available/i.test(v) && !/disabled/i.test(v);
            return (
              <div key={k} className="gg-panel p-2.5 flex flex-col gap-1">
                <span className="font-medium capitalize">{k.replace(/_/g, ' ')}</span>
                <Badge tone={good ? 'success' : 'warning'}>{v}</Badge>
              </div>
            );
          })}
        </div>
      </div>

      {/* Main Charts */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <div className="gg-card p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h3 className="text-sm font-semibold">24h National Demand vs. Predicted Renewable Supply (MW)</h3>
              <p className="text-xs gg-muted">Chronological test-split predictions (`demand_nldc_hourly` + `solar` + `wind`)</p>
            </div>
            <button type="button" onClick={() => onNavigate('forecasting')} className="text-xs text-sky-500 hover:underline">
              Explore Forecasting →
            </button>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={mergedHorizon}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                <XAxis dataKey="ts" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Area type="monotone" dataKey="demand_mw" name="Demand P50 (MW)" stroke="#0ea5e9" fill="#0ea5e9" fillOpacity={0.18} />
                <Area type="monotone" dataKey="renewable_mw" name="Renewable Total (MW)" stroke="#10b981" fill="#10b981" fillOpacity={0.22} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="gg-card p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h3 className="text-sm font-semibold">Solar vs. Wind Generation Trajectory (MW)</h3>
              <p className="text-xs gg-muted">Validated astronomical night zero-solar physics enforcement (`v5.2`)</p>
            </div>
            <button type="button" onClick={() => onNavigate('digital_twin')} className="text-xs text-sky-500 hover:underline">
              Open Digital Twin →
            </button>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={mergedHorizon}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                <XAxis dataKey="ts" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Bar dataKey="solar_mw" name="Solar P50 (MW)" fill="#f59e0b" radius={[3, 3, 0, 0]} />
                <Bar dataKey="wind_mw" name="Wind P50 (MW)" fill="#06b6d4" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Recent Runs & Events */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="gg-card p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold">Recent Optimization & Quantum Experiments</h3>
            <button type="button" onClick={() => onNavigate('history')} className="text-xs text-sky-500 hover:underline">
              Full History →
            </button>
          </div>
          {experiments.length === 0 ? (
            <p className="text-xs gg-muted py-4">No persisted experiments recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="gg-muted border-b gg-border">
                  <tr>
                    <th className="py-2 pr-2">ID</th>
                    <th className="py-2 pr-2">Kind</th>
                    <th className="py-2 pr-2">Scenario</th>
                    <th className="py-2 pr-2">Cost</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y gg-border">
                  {experiments.map((ex, i) => (
                    <tr key={i}>
                      <td className="py-2 pr-2 font-mono">{String(ex.experiment_uid)}</td>
                      <td className="py-2 pr-2">{String(ex.kind)}</td>
                      <td className="py-2 pr-2">{String(ex.scenario_id)}</td>
                      <td className="py-2 pr-2 font-mono">{ex.objective_cost !== null && ex.objective_cost !== undefined ? Number(ex.objective_cost).toFixed(2) : 'Unavailable'}</td>
                      <td className="py-2">
                        <Badge tone={ex.feasible ? 'success' : 'warning'}>{String(ex.status)}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="gg-card p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold">Latest MILP Runs (`gridguard.optimization_results`)</h3>
            <button type="button" onClick={() => onNavigate('milp')} className="text-xs text-sky-500 hover:underline">
              Launch MILP →
            </button>
          </div>
          {milpRuns.length === 0 ? (
            <p className="text-xs gg-muted py-4">No persisted MILP runs yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="gg-muted border-b gg-border">
                  <tr>
                    <th className="py-2 pr-2">Run ID</th>
                    <th className="py-2 pr-2">Scenario</th>
                    <th className="py-2 pr-2">Mode</th>
                    <th className="py-2 pr-2">Cost</th>
                    <th className="py-2">Feasible</th>
                  </tr>
                </thead>
                <tbody className="divide-y gg-border">
                  {milpRuns.map((mr, i) => (
                    <tr key={i}>
                      <td className="py-2 pr-2 font-mono">#{String(mr.run_id)}</td>
                      <td className="py-2 pr-2">{String(mr.scenario_id)}</td>
                      <td className="py-2 pr-2">{String(mr.mode || mr.solver_name)}</td>
                      <td className="py-2 pr-2 font-mono">{mr.objective_value !== null ? Number(mr.objective_value).toFixed(2) : 'Infeasible'}</td>
                      <td className="py-2">
                        <Badge tone={mr.feasible ? 'success' : 'danger'}>{mr.feasible ? 'VALIDATED' : 'VIOLATION'}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
