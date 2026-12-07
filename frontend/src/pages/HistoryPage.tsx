import React, { useEffect, useState } from 'react';
import { Download, Search } from 'lucide-react';
import { apiFetch, downloadReportExport } from '../services/api';
import { Badge, LoadingState, NoticeBanner } from '../components/common/StatusUI';

export const HistoryPage: React.FC = () => {
  const [items, setItems] = useState<Array<Record<string, unknown>>>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [kind, setKind] = useState('all');
  const [selectedDetail, setSelectedDetail] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  const loadPage = (p: number, q: string, k: string) => {
    setLoading(true);
    apiFetch<{ total: number; items: Array<Record<string, unknown>> }>(
      `/api/experiments?page=${p}&page_size=15&search=${encodeURIComponent(q)}&kind=${k}`,
    )
      .then((res) => {
        setItems(res.items || []);
        setTotal(res.total || 0);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : 'History failed'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadPage(page, search, kind);
  }, [page, kind]);

  const inspectItem = async (item: Record<string, unknown>) => {
    setErr(null);
    try {
      if (item.kind === 'quantum_qaoa') {
        const d = await apiFetch<Record<string, unknown>>(`/api/quantum/runs/${item.raw_id}`);
        setSelectedDetail(d);
      } else {
        const d = await apiFetch<Record<string, unknown>>(`/api/optimization/${item.raw_id}`);
        setSelectedDetail(d);
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Detail fetch failed');
    }
  };

  return (
    <div className="space-y-6">
      <div className="gg-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative">
            <Search className="w-4 h-4 absolute left-2.5 top-2.5 gg-muted" />
            <input
              type="text"
              placeholder="Search scenario, ID, mode..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  setPage(1);
                  loadPage(1, search, kind);
                }
              }}
              className="pl-8 pr-3 py-1.5 rounded-lg border gg-border gg-panel text-sm w-60"
            />
          </div>
          <select
            value={kind}
            onChange={(e) => {
              setKind(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border gg-border gg-panel px-2.5 py-1.5 text-sm"
          >
            <option value="all">All Experiments ({total})</option>
            <option value="milp">Classical MILP Only</option>
            <option value="quantum">Quantum QAOA Only</option>
          </select>
          <button
            type="button"
            onClick={() => {
              setPage(1);
              loadPage(1, search, kind);
            }}
            className="px-3 py-1.5 rounded-lg bg-sky-600 text-white text-xs font-semibold hover:bg-sky-500"
          >
            Search
          </button>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="px-2.5 py-1 rounded border gg-border disabled:opacity-40"
          >
            Prev
          </button>
          <span className="font-mono">Page {page}</span>
          <button
            type="button"
            disabled={page * 15 >= total}
            onClick={() => setPage((p) => p + 1)}
            className="px-2.5 py-1 rounded border gg-border disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>

      {err && <NoticeBanner tone="warning" title="History Notice" message={err} />}
      {loading ? (
        <LoadingState label="Querying persisted experiment records..." />
      ) : (
        <div className="gg-card p-4 overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="gg-muted border-b gg-border">
              <tr>
                <th className="py-2 pr-2">Experiment ID</th>
                <th className="py-2 pr-2">Type</th>
                <th className="py-2 pr-2">Scenario</th>
                <th className="py-2 pr-2">Mode / Problem</th>
                <th className="py-2 pr-2">Solver / Backend</th>
                <th className="py-2 pr-2">Cost</th>
                <th className="py-2 pr-2">Runtime</th>
                <th className="py-2 pr-2">Status</th>
                <th className="py-2">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y gg-border">
              {items.map((it) => (
                <tr key={String(it.experiment_uid)}>
                  <td className="py-2 pr-2 font-mono">{String(it.experiment_uid)}</td>
                  <td className="py-2 pr-2">{String(it.kind)}</td>
                  <td className="py-2 pr-2 font-mono">{String(it.scenario_id)}</td>
                  <td className="py-2 pr-2">{String(it.model_or_problem)}</td>
                  <td className="py-2 pr-2">{String(it.solver_or_backend)}</td>
                  <td className="py-2 pr-2 font-mono">{it.objective_cost !== null ? Number(it.objective_cost).toFixed(2) : 'N/A'}</td>
                  <td className="py-2 pr-2 font-mono">{Number(it.runtime_seconds).toFixed(3)}s</td>
                  <td className="py-2 pr-2">
                    <Badge tone={it.feasible ? 'success' : 'warning'}>{String(it.status)}</Badge>
                  </td>
                  <td className="py-2 flex items-center gap-1.5">
                    <button type="button" onClick={() => inspectItem(it)} className="px-2 py-0.5 rounded border gg-border hover:bg-slate-500/10">
                      Inspect
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        downloadReportExport(it.kind === 'quantum_qaoa' ? 'qaoa' : 'milp', 'csv', String(it.raw_id)).catch((e) => setErr(e.message))
                      }
                      className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded border gg-border hover:bg-slate-500/10"
                    >
                      <Download className="w-3 h-3" /> CSV
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {selectedDetail && (
        <div className="gg-card p-4 space-y-2">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Reproducible Experiment Snapshot</h3>
            <button type="button" onClick={() => setSelectedDetail(null)} className="text-xs text-sky-500 hover:underline">
              Close
            </button>
          </div>
          <pre className="gg-panel p-3 text-[11px] font-mono overflow-x-auto max-h-96">
            {JSON.stringify(selectedDetail, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
};
