import React, { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Download, Play } from 'lucide-react';
import { apiFetch, downloadReportExport } from '../services/api';
import { pollJobUntilDone, useAuth } from '../hooks/useAuth';
import type { ScenarioItem } from '../types/gridguard';
import { Badge, KpiCard, NoticeBanner } from '../components/common/StatusUI';

export const QuantumPage: React.FC = () => {
  const { hasPermission } = useAuth();
  const [scenarios, setScenarios] = useState<ScenarioItem[]>([]);
  const [qStatus, setQStatus] = useState<Record<string, unknown> | null>(null);
  const [scenarioId, setScenarioId] = useState('demand_spike');
  const [problemId, setProblemId] = useState('discrete_recovery_v1');
  const [reps, setReps] = useState(2);
  const [shots, setShots] = useState(1024);
  const [optimizer, setOptimizer] = useState('COBYLA');
  const [simulator, setSimulator] = useState('aer_qasm_simulator');
  const [seed, setSeed] = useState(42);
  const [quboPreview, setQuboPreview] = useState<Record<string, unknown> | null>(null);
  const [expResult, setExpResult] = useState<Record<string, unknown> | null>(null);
  const [jobNote, setJobNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<{ scenarios: ScenarioItem[] }>('/api/scenarios').then((r) => setScenarios(r.scenarios || [])).catch(() => {});
    apiFetch<Record<string, unknown>>('/api/quantum/status').then(setQStatus).catch(() => {});
  }, []);

  const generateQubo = async () => {
    setErr(null);
    setBusy(true);
    try {
      const res = await apiFetch<Record<string, unknown>>('/api/quantum/qubo/generate', {
        method: 'POST',
        body: JSON.stringify({ scenario_id: scenarioId, problem_id: problemId }),
      });
      setQuboPreview(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'QUBO generation failed');
    } finally {
      setBusy(false);
    }
  };

  const runQaoa = async () => {
    setErr(null);
    setJobNote(null);
    setBusy(true);
    try {
      if (hasPermission('run_optimization')) {
        const job = await apiFetch<{ job_id: string }>('/api/jobs/qaoa', {
          method: 'POST',
          body: JSON.stringify({ scenario_id: scenarioId, problem_id: problemId, reps, shots, simulator_name: simulator, optimizer_name: optimizer, seed }),
        });
        setJobNote(`Queued QAOA simulator job ${job.job_id}...`);
        const done = await pollJobUntilDone(job.job_id, (j) => setJobNote(`Job ${j.job_id}: ${j.status}`));
        if (done.status === 'failed' || !done.result_id) throw new Error(done.error_message || 'QAOA job failed');
        const full = await apiFetch<Record<string, unknown>>(`/api/quantum/runs/${done.result_id}`);
        setExpResult(full);
      } else {
        const res = await apiFetch<Record<string, unknown>>('/api/quantum/qaoa/run', {
          method: 'POST',
          body: JSON.stringify({ scenario_id: scenarioId, problem_id: problemId, reps, shots, simulator_name: simulator, optimizer_name: optimizer, seed }),
        });
        setExpResult(res);
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'QAOA run failed');
    } finally {
      setBusy(false);
    }
  };

  const quboObj = ((expResult?.metadata as Record<string, unknown> | undefined)?.qubo || quboPreview?.qubo) as Record<string, unknown> | undefined;
  const isingObj = ((expResult?.metadata as Record<string, unknown> | undefined)?.ising || quboPreview?.ising) as Record<string, unknown> | undefined;
  const qaoaRes = (expResult?.qaoa_result || {}) as Record<string, unknown>;
  const candidates = (expResult?.candidates || []) as Array<Record<string, unknown>>;
  const bestFeas = expResult?.best_feasible_candidate as Record<string, unknown> | null | undefined;
  const countsMap = (qaoaRes.measurement_counts || {}) as Record<string, number>;
  const histogram = Object.entries(countsMap)
    .slice(0, 12)
    .map(([bitstring, count]) => ({ bitstring, count }));

  const qMat = (quboObj?.q_matrix || []) as number[][];
  const vars = (quboObj?.variables || []) as Array<Record<string, unknown>>;
  const hFields = (isingObj?.linear_fields || []) as number[];

  return (
    <div className="space-y-6">
      <NoticeBanner
        tone="warning"
        title="Classical Simulator Provenance (`is_real_quantum_hardware: false`)"
        message={`All QAOA circuits run locally on Qiskit (${String((qStatus?.framework as Record<string, string> | undefined)?.qiskit || '2.6.3')}) + Qiskit Aer CPU simulator. Simulator results must NEVER be presented as physical quantum hardware execution or quantum speedup.`}
      />

      {/* Quantum Controls */}
      <div className="gg-card p-4 space-y-4">
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-3">
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Scenario</label>
            <select value={scenarioId} onChange={(e) => setScenarioId(e.target.value)} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5 text-xs">
              {scenarios.map((s) => (
                <option key={s.scenario_id} value={s.scenario_id}>{s.scenario_id}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Problem / Qubits</label>
            <select value={problemId} onChange={(e) => setProblemId(e.target.value)} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5 text-xs">
              <option value="discrete_recovery_v1">discrete_recovery_v1 (6q)</option>
              <option value="discrete_recovery_8q">discrete_recovery_8q (8q)</option>
              <option value="discrete_recovery_10q">discrete_recovery_10q (10q)</option>
              <option value="discrete_recovery_12q">discrete_recovery_12q (12q)</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Depth p</label>
            <select value={reps} onChange={(e) => setReps(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5 text-xs">
              {[1, 2, 3].map((p) => <option key={p} value={p}>p = {p}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Shots</label>
            <select value={shots} onChange={(e) => setShots(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5 text-xs">
              {[512, 1024, 2048].map((sh) => <option key={sh} value={sh}>{sh}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Optimizer</label>
            <select value={optimizer} onChange={(e) => setOptimizer(e.target.value)} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5 text-xs">
              <option value="COBYLA">COBYLA</option>
              <option value="SPSA">SPSA</option>
              <option value="Nelder-Mead">Nelder-Mead</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Backend</label>
            <select value={simulator} onChange={(e) => setSimulator(e.target.value)} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5 text-xs">
              <option value="aer_qasm_simulator">Aer QASM Simulator</option>
              <option value="statevector">Exact Statevector</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Random Seed</label>
            <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} className="w-full rounded border gg-border gg-panel px-2.5 py-1.5 text-xs font-mono" />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={busy} onClick={generateQubo} className="px-3.5 py-2 rounded-lg border gg-border text-xs font-semibold hover:bg-slate-500/10 disabled:opacity-50">
              Generate QUBO & Ising Matrix
            </button>
            <button type="button" disabled={busy} onClick={runQaoa} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-sky-600 text-white text-xs font-semibold hover:bg-sky-500 disabled:opacity-50">
              <Play className="w-3.5 h-3.5" /> {busy ? 'Simulating QAOA & Validating AC PF...' : 'Run Hybrid QAOA Experiment'}
            </button>
          </div>
          {expResult?.experiment_id !== undefined && (
            <div className="flex items-center gap-2">
              {(['csv', 'xlsx', 'pdf'] as const).map((fmt) => (
                <button key={fmt} type="button" onClick={() => downloadReportExport('qaoa', fmt, String(expResult.experiment_id)).catch((e) => setErr(e.message))} className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border gg-border text-xs font-semibold uppercase hover:bg-slate-500/10">
                  <Download className="w-3 h-3" /> {fmt}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {jobNote && <NoticeBanner tone="info" title="Async Quantum Simulation Status" message={jobNote} />}
      {err && <NoticeBanner tone="danger" title="Quantum Service Error" message={err} />}

      {expResult && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
            <KpiCard
              label="Selected Solution Source"
              value={String(expResult.source_selected)}
              subtitle={expResult.fallback_reason ? String(expResult.fallback_reason) : 'AC-validated QAOA candidate'}
              badge={<Badge tone={expResult.source_selected === 'qaoa_validated_feasible' ? 'success' : 'warning'}>{expResult.fallback_used ? 'Fallback' : 'QAOA Valid'}</Badge>}
            />
            <KpiCard label="Best Feasible Bitstring" value={bestFeas ? String(bestFeas.bitstring) : 'None Valid'} subtitle={bestFeas ? `Cost: ${Number(bestFeas.true_operating_cost).toFixed(2)}` : 'All rejected by AC PF'} />
            <KpiCard label="QAOA Circuit / Runtime" value={`${String(qaoaRes.circuit_depth)} depth`} subtitle={`${String(qaoaRes.runtime_seconds)}s · ${String(qaoaRes.objective_evals)} evals`} />
            <KpiCard label="Valid Pool Rate" value={String((expResult.comparison_metrics as Record<string, unknown>).feasible_candidate_rate_pct)} unit="%" subtitle={`${String((expResult.comparison_metrics as Record<string, unknown>).feasible_candidates_count)} / ${String((expResult.comparison_metrics as Record<string, unknown>).candidates_evaluated)} AC-feasible`} />
            <KpiCard label="Backend Executed" value={String(qaoaRes.simulator_name)} subtitle="Local CPU Simulation Only" />
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            <div className="gg-card p-4">
              <h3 className="text-sm font-semibold mb-3">Measurement Bitstring Shot Distribution (Top 12)</h3>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={histogram}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                    <XAxis dataKey="bitstring" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="count" name="Measured Shots" fill="#8b5cf6" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="gg-card p-4">
              <h3 className="text-sm font-semibold mb-3">Decoded Candidates vs. Classical 24h AC Feasibility Gate</h3>
              <div className="overflow-x-auto max-h-64">
                <table className="w-full text-xs text-left">
                  <thead className="gg-muted border-b gg-border">
                    <tr>
                      <th className="py-1.5 pr-2">Bitstring</th>
                      <th className="py-1.5 pr-2">Shots</th>
                      <th className="py-1.5 pr-2">QUBO Energy</th>
                      <th className="py-1.5 pr-2">AC Cost</th>
                      <th className="py-1.5 pr-2">Trafo %</th>
                      <th className="py-1.5">AC Gate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y gg-border">
                    {candidates.map((c, idx) => (
                      <tr key={idx}>
                        <td className="py-1.5 pr-2 font-mono font-semibold">{String(c.bitstring)}</td>
                        <td className="py-1.5 pr-2 font-mono">{String(c.sample_count)}</td>
                        <td className="py-1.5 pr-2 font-mono">{Number(c.qubo_total_energy).toFixed(2)}</td>
                        <td className="py-1.5 pr-2 font-mono">{c.true_operating_cost !== null && c.true_operating_cost !== undefined ? Number(c.true_operating_cost).toFixed(2) : 'N/A'}</td>
                        <td className="py-1.5 pr-2 font-mono">{c.max_trafo_pct !== null && c.max_trafo_pct !== undefined ? `${Number(c.max_trafo_pct).toFixed(1)}%` : 'N/A'}</td>
                        <td className="py-1.5">
                          <Badge tone={c.grid_feasible ? 'success' : 'danger'}>{String(c.validation_status)}</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}

      {/* QUBO & Ising Matrix Visualizer */}
      {quboObj && isingObj && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
          <div className="gg-card p-4 space-y-3">
            <h3 className="text-sm font-semibold">QUBO Decision Variables & Penalty Scaling (`{String(quboObj.num_variables)} x {String(quboObj.num_variables)}`)</h3>
            <div className="space-y-1.5 text-xs">
              {vars.map((v) => (
                <div key={String(v.index)} className="gg-panel px-3 py-1.5 flex items-center justify-between">
                  <span className="font-mono font-semibold">x_{String(v.index)} ({String(v.name)})</span>
                  <span className="gg-muted">{Number(v.capacity_kw).toFixed(1)} kW · {v.available ? 'Available' : 'DISABLED'}</span>
                </div>
              ))}
            </div>
            <div className="text-xs font-mono gg-panel p-2.5 overflow-x-auto">
              Q Matrix Preview (diag): {JSON.stringify(qMat.map((r, i) => Number(r[i].toFixed(1))))}
            </div>
          </div>

          <div className="gg-card p-4 space-y-3">
            <h3 className="text-sm font-semibold">Ising Hamiltonian (`H = C + Σ hᵢ Zᵢ + Σ Jᵢⱼ ZᵢZⱼ`)</h3>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="gg-panel p-2.5">
                <span className="gg-muted">Constant Offset C:</span>
                <div className="font-mono font-bold mt-0.5">{Number(isingObj.constant_offset).toFixed(2)}</div>
              </div>
              <div className="gg-panel p-2.5">
                <span className="gg-muted">Nonzero ZZ Couplings:</span>
                <div className="font-mono font-bold mt-0.5">{String((isingObj.metadata as Record<string, unknown>)?.nonzero_couplings ?? 0)} edges</div>
              </div>
            </div>
            <div className="space-y-1 text-xs">
              {hFields.map((h, i) => (
                <div key={i} className="flex items-center justify-between gg-panel px-3 py-1 font-mono">
                  <span>h_{i} (Z_{i})</span>
                  <span>{h.toFixed(3)}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
