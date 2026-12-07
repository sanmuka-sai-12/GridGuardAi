import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Download } from 'lucide-react';
import { apiFetch, downloadReportExport } from '../services/api';
import { Badge, LoadingState, NoticeBanner } from '../components/common/StatusUI';

export const ComparisonPage: React.FC = () => {
  const [bench, setBench] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<Record<string, unknown>>('/api/quantum/benchmarks')
      .then(setBench)
      .catch((e) => setErr(e instanceof Error ? e.message : 'Benchmarks unavailable'))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingState label="Loading MILP vs QUBO vs QAOA verified benchmarks..." />;
  if (err || !bench) return <NoticeBanner tone="warning" title="Benchmarks Unavailable" message={err || 'No snapshot.'} />;

  const rows = (bench.scenario_benchmarks || []) as Array<Record<string, unknown>>;
  const depthShots = (bench.depth_and_shot_sweep || []) as Array<Record<string, unknown>>;
  const scaling = (bench.qubit_scaling_sweep || []) as Array<Record<string, unknown>>;

  const costCompareData = rows
    .filter((r) => r.hybrid_feasible_cost !== null && r.milp_cost !== null)
    .map((r) => ({
      scenario: String(r.scenario_id),
      milp_cost: Number(r.milp_cost),
      hybrid_qaoa_cost: Number(r.hybrid_feasible_cost),
      milp_ms: Number(r.milp_runtime_s) * 1000,
      qaoa_ms: Number(r.qaoa_runtime_s) * 1000,
    }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <NoticeBanner
          tone="info"
          title="Equivalent Objective Verification Policy"
          message="Exact QUBO / SA / QAOA are compared strictly on QUBO energy (0.0% gap observed), while Hybrid QAOA vs. MILP are compared strictly on 24h AC-validated operating cost. Zero quantum speedup or QPU superiority is claimed."
        />
        <div className="flex items-center gap-2">
          {(['csv', 'xlsx', 'pdf'] as const).map((fmt) => (
            <button
              key={fmt}
              type="button"
              onClick={() => downloadReportExport('benchmark', fmt).catch((e) => setErr(e.message))}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border gg-border text-xs font-semibold uppercase hover:bg-slate-500/10"
            >
              <Download className="w-3.5 h-3.5" /> {fmt}
            </button>
          ))}
        </div>
      </div>

      {/* Main Comparison Table */}
      <div className="gg-card p-4">
        <h3 className="text-sm font-semibold mb-3">Classical MILP vs. Exact/SA QUBO vs. QAOA vs. Hybrid Validation</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="gg-muted border-b gg-border">
              <tr>
                <th className="py-2 pr-2">Scenario</th>
                <th className="py-2 pr-2">MILP Cost (HiGHS)</th>
                <th className="py-2 pr-2">MILP Time</th>
                <th className="py-2 pr-2">Exact QUBO Energy</th>
                <th className="py-2 pr-2">QAOA Best Energy</th>
                <th className="py-2 pr-2">QAOA Time</th>
                <th className="py-2 pr-2">Hybrid AC Cost</th>
                <th className="py-2 pr-2">AC Gap vs MILP</th>
                <th className="py-2">Pool Feasible %</th>
              </tr>
            </thead>
            <tbody className="divide-y gg-border">
              {rows.map((r, i) => (
                <tr key={i}>
                  <td className="py-2 pr-2 font-mono font-semibold">{String(r.scenario_id)}</td>
                  <td className="py-2 pr-2 font-mono">{r.milp_feasible ? Number(r.milp_cost).toFixed(2) : 'Infeasible'}</td>
                  <td className="py-2 pr-2 font-mono">{Number(r.milp_runtime_s).toFixed(4)}s</td>
                  <td className="py-2 pr-2 font-mono">{Number(r.exact_qubo_total_energy).toFixed(2)} ({String(r.exact_qubo_bits)})</td>
                  <td className="py-2 pr-2 font-mono">{Number(r.qaoa_best_qubo_energy).toFixed(2)} ({String(r.qaoa_best_bits)})</td>
                  <td className="py-2 pr-2 font-mono">{Number(r.qaoa_runtime_s).toFixed(3)}s</td>
                  <td className="py-2 pr-2 font-mono">{r.hybrid_feasible_cost !== null ? `${Number(r.hybrid_feasible_cost).toFixed(2)} (${String(r.hybrid_feasible_bits)})` : 'None Valid'}</td>
                  <td className="py-2 pr-2 font-mono">{r.ac_cost_approx_gap_pct !== null ? `${Number(r.ac_cost_approx_gap_pct).toFixed(2)}%` : 'N/A'}</td>
                  <td className="py-2">
                    <Badge tone={Number(r.feasible_candidate_rate_pct) > 0 ? 'success' : 'danger'}>
                      {String(r.feasible_candidate_rate_pct)}%
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <div className="gg-card p-4">
          <h3 className="text-sm font-semibold mb-3">AC-Validated Operating Cost: MILP vs. Hybrid QAOA</h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={costCompareData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                <XAxis dataKey="scenario" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Bar dataKey="milp_cost" name="MILP Optimal Cost" fill="#10b981" />
                <Bar dataKey="hybrid_qaoa_cost" name="Hybrid QAOA Feasible Cost" fill="#0ea5e9" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="gg-card p-4">
          <h3 className="text-sm font-semibold mb-3">Qubit Scaling Profile (`6` → `12` Qubits on `AerSimulator`)</h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={scaling}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                <XAxis dataKey="num_qubits" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="qaoa_runtime_s" name="QAOA Sim Runtime (s)" stroke="#8b5cf6" strokeWidth={2} />
                <Line type="monotone" dataKey="exact_runtime_s" name="Exact Enumeration Runtime (s)" stroke="#f59e0b" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Depth x Shot Convergence */}
      <div className="gg-card p-4">
        <h3 className="text-sm font-semibold mb-3">QAOA Depth (`p = 1..3`) & Shot (`512..2048`) Expected Energy Convergence (`demand_spike`)</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="gg-muted border-b gg-border">
              <tr>
                <th className="py-1.5 pr-2">Depth p</th>
                <th className="py-1.5 pr-2">Shots</th>
                <th className="py-1.5 pr-2">Circuit Depth</th>
                <th className="py-1.5 pr-2">COBYLA Evals</th>
                <th className="py-1.5 pr-2">Converged</th>
                <th className="py-1.5 pr-2">Runtime (s)</th>
                <th className="py-1.5">Expected Ising ⟨H⟩</th>
              </tr>
            </thead>
            <tbody className="divide-y gg-border">
              {depthShots.map((d, i) => (
                <tr key={i}>
                  <td className="py-1.5 pr-2 font-mono">{String(d.reps)}</td>
                  <td className="py-1.5 pr-2 font-mono">{String(d.shots)}</td>
                  <td className="py-1.5 pr-2 font-mono">{String(d.depth)}</td>
                  <td className="py-1.5 pr-2 font-mono">{String(d.evals)}</td>
                  <td className="py-1.5 pr-2"><Badge tone={d.converged ? 'success' : 'warning'}>{String(d.converged)}</Badge></td>
                  <td className="py-1.5 pr-2 font-mono">{Number(d.runtime_s).toFixed(4)}s</td>
                  <td className="py-1.5 font-mono">{Number(d.expected_energy).toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
