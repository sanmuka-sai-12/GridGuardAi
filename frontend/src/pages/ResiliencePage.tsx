import React, { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Download } from 'lucide-react';
import { apiFetch, downloadReportExport } from '../services/api';
import { Badge, LoadingState, NoticeBanner } from '../components/common/StatusUI';

export const ResiliencePage: React.FC = () => {
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<Record<string, unknown>>('/api/resilience/summary')
      .then(setData)
      .catch((e) => setErr(e instanceof Error ? e.message : 'Failed loading resilience summary'))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingState label="Aggregating verified MILP & Quantum resilience KPIs..." />;
  if (err || !data) return <NoticeBanner tone="warning" title="Resilience Data Unavailable" message={err || 'Missing benchmark JSON.'} />;

  const dtScenarios = (data.dt_scenarios || []) as Array<Record<string, unknown>>;
  const modeSweep = (data.dt_6_mode_sweep || []) as Array<Record<string, unknown>>;

  const chartRows = dtScenarios.map((sc) => {
    const strats = (sc.strategies || []) as Array<Record<string, unknown>>;
    const noOpt = strats.find((s) => s.strategy === 'no_optimization');
    const rule = strats.find((s) => s.strategy === 'rule_based');
    const milp = strats.find((s) => String(s.strategy).startsWith('milp:'));
    return {
      scenario: String(sc.scenario_id),
      no_opt_trafo: Number(noOpt?.max_trafo_pct ?? 0),
      rule_trafo: Number(rule?.max_trafo_pct ?? 0),
      milp_trafo: Number(milp?.max_trafo_pct ?? 0),
      milp_crit_pct: Number(milp?.critical_served_pct ?? 0),
      milp_ren_pct: Number(milp?.renewable_util_pct ?? 0),
    };
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <NoticeBanner tone="info" title="Direct Measured Resilience KPIs (Zero Invented Composite Index)" message={String(data.formula_note)} />
        <div className="flex items-center gap-2">
          {(['csv', 'xlsx', 'pdf'] as const).map((fmt) => (
            <button
              key={fmt}
              type="button"
              onClick={() => downloadReportExport('resilience', fmt).catch((e) => setErr(e.message))}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border gg-border text-xs font-semibold uppercase hover:bg-slate-500/10"
            >
              <Download className="w-3.5 h-3.5" /> {fmt}
            </button>
          ))}
        </div>
      </div>

      <div className="gg-card p-4">
        <h3 className="text-sm font-semibold mb-3">Substation Transformer Peak Loading (%) Across All 10 Contingencies (`100%` Thermal Limit)</h3>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartRows}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
              <XAxis dataKey="scenario" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend />
              <Bar dataKey="no_opt_trafo" name="No Optimization (%)" fill="#ef4444" />
              <Bar dataKey="rule_trafo" name="Rule-Based EMS (%)" fill="#f59e0b" />
              <Bar dataKey="milp_trafo" name="MILP Optimal (%)" fill="#10b981" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Scenario-Wise Resilience Matrix */}
      <div className="gg-card p-4">
        <h3 className="text-sm font-semibold mb-3">Scenario-Wise Strategy Matrix (No-Opt vs. Rule-Based vs. MILP)</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="gg-muted border-b gg-border">
              <tr>
                <th className="py-2 pr-2">Scenario</th>
                <th className="py-2 pr-2">Strategy</th>
                <th className="py-2 pr-2">Cost</th>
                <th className="py-2 pr-2">Critical %</th>
                <th className="py-2 pr-2">Unserved kWh</th>
                <th className="py-2 pr-2">Ren Util %</th>
                <th className="py-2 pr-2">Diesel kWh</th>
                <th className="py-2 pr-2">Trafo %</th>
                <th className="py-2">Validation</th>
              </tr>
            </thead>
            <tbody className="divide-y gg-border">
              {dtScenarios.flatMap((sc) =>
                ((sc.strategies || []) as Array<Record<string, unknown>>).map((st, idx) => (
                  <tr key={`${String(sc.scenario_id)}-${idx}`}>
                    <td className="py-1.5 pr-2 font-mono">{String(sc.scenario_id)}</td>
                    <td className="py-1.5 pr-2 font-mono">{String(st.strategy)}</td>
                    <td className="py-1.5 pr-2 font-mono">{Number(st.true_operating_cost).toFixed(2)}</td>
                    <td className="py-1.5 pr-2 font-mono">{Number(st.critical_served_pct).toFixed(1)}%</td>
                    <td className="py-1.5 pr-2 font-mono">{Number(st.unserved_kwh).toFixed(2)}</td>
                    <td className="py-1.5 pr-2 font-mono">{Number(st.renewable_util_pct).toFixed(1)}%</td>
                    <td className="py-1.5 pr-2 font-mono">{Number(st.diesel_kwh).toFixed(1)}</td>
                    <td className="py-1.5 pr-2 font-mono">{Number(st.max_trafo_pct).toFixed(2)}%</td>
                    <td className="py-1.5">
                      <Badge tone={st.grid_feasible ? 'success' : 'danger'}>{String(st.validation_status)}</Badge>
                    </td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* 6-Mode Baseline Sweep */}
      <div className="gg-card p-4">
        <h3 className="text-sm font-semibold mb-3">Baseline 6-Mode MILP Tradeoff (`baseline_normal`)</h3>
        <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
          {modeSweep.map((m, i) => (
            <div key={i} className="gg-panel p-3 space-y-1">
              <div className="font-mono font-semibold truncate">{String(m.strategy)}</div>
              <div>Cost: <span className="font-mono font-bold">{Number(m.true_operating_cost).toFixed(2)}</span></div>
              <div>Ren: <span className="font-mono">{Number(m.renewable_util_pct).toFixed(2)}%</span></div>
              <div>BESS: <span className="font-mono">{Number(m.bess_throughput_kwh).toFixed(1)} kWh</span></div>
              <Badge tone={m.grid_feasible ? 'success' : 'danger'}>{m.grid_feasible ? 'VALIDATED' : 'VIOLATIONS'}</Badge>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
