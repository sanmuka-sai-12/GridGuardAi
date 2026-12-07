import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { apiFetch } from '../services/api';
import { Badge, KpiCard, LoadingState, NoticeBanner } from '../components/common/StatusUI';

export const MonitoringPage: React.FC = () => {
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = () => {
    setLoading(true);
    apiFetch<Record<string, unknown>>('/api/monitoring/health')
      .then(setHealth)
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    refresh();
  }, []);

  if (loading && !health) return <LoadingState label="Probing backend services, database, and verification gates..." />;
  if (!health) return <NoticeBanner tone="danger" title="Monitoring Unavailable" message="Health endpoint failed." />;

  const services = (health.services || {}) as Record<string, string>;
  const proc = (health.process_metrics || {}) as Record<string, number>;
  const jobs = (health.recent_jobs || []) as Array<Record<string, unknown>>;
  const audits = (health.recent_audit_logs || []) as Array<Record<string, unknown>>;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div className="text-xs gg-muted">Live backend probe @ UTC {String(health.timestamp_utc)} (zero fabricated uptime percentages)</div>
        <button type="button" onClick={refresh} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border gg-border text-xs font-semibold hover:bg-slate-500/10">
          <RefreshCw className="w-3.5 h-3.5" /> Refresh Telemetry
        </button>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard label="Backend Process RSS" value={proc.rss_memory_mb} unit="MB" subtitle={`CPU snapshot: ${proc.cpu_percent ?? 0}%`} />
        <KpiCard label="PostgreSQL Status" value={services.postgres_db} badge={<Badge tone={services.postgres_db === 'connected' ? 'success' : 'danger'}>{services.postgres_db}</Badge>} />
        <KpiCard label="Recent Jobs / Failed" value={`${health.recent_jobs_count} / ${health.failed_jobs_count}`} badge={<Badge tone={Number(health.failed_jobs_count) > 0 ? 'warning' : 'success'}>{Number(health.failed_jobs_count) === 0 ? 'Healthy' : 'Errors Logged'}</Badge>} />
        <KpiCard label="QPU Hardware Gate" value={services.quantum_hardware} subtitle="Local Aer simulator active" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="gg-card p-4">
          <h3 className="text-sm font-semibold mb-3">Background Optimization Job Queue (`gridguard.optimization_jobs`)</h3>
          {jobs.length === 0 ? (
            <p className="text-xs gg-muted">No async jobs submitted yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="gg-muted border-b gg-border">
                  <tr>
                    <th className="py-1.5 pr-2">Job ID</th>
                    <th className="py-1.5 pr-2">Type</th>
                    <th className="py-1.5 pr-2">Scenario</th>
                    <th className="py-1.5 pr-2">Status</th>
                    <th className="py-1.5">Runtime</th>
                  </tr>
                </thead>
                <tbody className="divide-y gg-border">
                  {jobs.map((j) => (
                    <tr key={String(j.job_id)}>
                      <td className="py-1.5 pr-2 font-mono">{String(j.job_id)}</td>
                      <td className="py-1.5 pr-2">{String(j.job_type)}</td>
                      <td className="py-1.5 pr-2">{String(j.scenario_id)}</td>
                      <td className="py-1.5 pr-2">
                        <Badge tone={j.status === 'completed' ? 'success' : j.status === 'failed' ? 'danger' : 'info'}>{String(j.status)}</Badge>
                      </td>
                      <td className="py-1.5 font-mono">{j.runtime_seconds !== null ? `${j.runtime_seconds}s` : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="gg-card p-4">
          <h3 className="text-sm font-semibold mb-3">Recent Audit Events (`gridguard.audit_logs`)</h3>
          {audits.length === 0 ? (
            <p className="text-xs gg-muted">No audit events recorded yet.</p>
          ) : (
            <div className="overflow-x-auto max-h-72">
              <table className="w-full text-xs text-left">
                <thead className="gg-muted border-b gg-border">
                  <tr>
                    <th className="py-1.5 pr-2">User (Role)</th>
                    <th className="py-1.5 pr-2">Action</th>
                    <th className="py-1.5 pr-2">Code</th>
                    <th className="py-1.5">UTC Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y gg-border">
                  {audits.map((a, i) => (
                    <tr key={i}>
                      <td className="py-1.5 pr-2">{String(a.username)} ({String(a.role)})</td>
                      <td className="py-1.5 pr-2 font-mono">{String(a.action)}</td>
                      <td className="py-1.5 pr-2"><Badge tone={Number(a.status_code) < 400 ? 'success' : 'danger'}>{String(a.status_code)}</Badge></td>
                      <td className="py-1.5 font-mono">{String(a.created_at)}</td>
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
