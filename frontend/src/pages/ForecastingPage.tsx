import React, { useEffect, useState } from 'react';
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Download } from 'lucide-react';
import { apiFetch, downloadReportExport } from '../services/api';
import type { ForecastResponse, MLModelInfo } from '../types/gridguard';
import { Badge, KpiCard, LoadingState, NoticeBanner } from '../components/common/StatusUI';

const FORECAST_TASKS = [
  'demand_nldc_hourly',
  'demand_daily_energy_mu',
  'demand_daily_peak_mw',
  'demand_grid_sentinel_hourly',
  'solar_generation_hourly',
  'wind_generation_hourly',
  'renewable_derived_hourly',
  'feeder_godishala_hourly',
  'feeder_ceew_bareilly',
  'battery_soh_rw',
];

export const ForecastingPage: React.FC = () => {
  const [models, setModels] = useState<MLModelInfo[]>([]);
  const [calibrationNote, setCalibrationNote] = useState<string>('');
  const [taskId, setTaskId] = useState('demand_nldc_hourly');
  const [horizon, setHorizon] = useState(48);
  const [offset, setOffset] = useState(0);
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [anomaly, setAnomaly] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(true);
  const [exportErr, setExportErr] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<{ models: MLModelInfo[]; calibration_notice: string }>('/api/ml/models')
      .then((m) => {
        setModels(m.models || []);
        setCalibrationNote(m.calibration_notice || '');
      })
      .catch(() => {});
    apiFetch<Record<string, unknown>>('/api/ml/anomaly?limit=80')
      .then(setAnomaly)
      .catch(() => {});
  }, []);

  useEffect(() => {
    setLoading(true);
    apiFetch<ForecastResponse>(`/api/ml/forecast/${taskId}?horizon=${horizon}&offset=${offset}`)
      .then(setForecast)
      .catch(() => setForecast(null))
      .finally(() => setLoading(false));
  }, [taskId, horizon, offset]);

  const activeMeta = models.find((m) => m.task_id === taskId);
  const tm = forecast?.test_metrics || activeMeta?.test_metrics || {};
  const cov = forecast?.uncertainty_coverage || activeMeta?.uncertainty_coverage || {};

  const handleExport = async (fmt: 'csv' | 'xlsx' | 'pdf') => {
    setExportErr(null);
    try {
      await downloadReportExport('forecast', fmt, taskId);
    } catch (e) {
      setExportErr(e instanceof Error ? e.message : 'Export failed');
    }
  };

  return (
    <div className="space-y-6">
      {calibrationNote && (
        <NoticeBanner tone="warning" title="Empirical Uncertainty Calibration Disclosure (M7)" message={calibrationNote} />
      )}

      {/* Controls */}
      <div className="gg-card p-4 flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Forecasting Task (`M0–M11`)</label>
            <select
              value={taskId}
              onChange={(e) => {
                setTaskId(e.target.value);
                setOffset(0);
              }}
              className="rounded-lg border gg-border gg-panel px-3 py-2 text-sm"
            >
              {FORECAST_TASKS.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Test Window Points ({horizon})</label>
            <input
              type="range"
              min={12}
              max={168}
              step={12}
              value={horizon}
              onChange={(e) => setHorizon(Number(e.target.value))}
              className="w-40"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold gg-muted mb-1">Slice Offset</label>
            <input
              type="number"
              min={0}
              max={1000}
              step={24}
              value={offset}
              onChange={(e) => setOffset(Math.max(0, Number(e.target.value)))}
              className="w-24 rounded-lg border gg-border gg-panel px-2.5 py-1.5 text-sm font-mono"
            />
          </div>
        </div>

        <div className="flex items-center gap-2">
          {(['csv', 'xlsx', 'pdf'] as const).map((fmt) => (
            <button
              key={fmt}
              type="button"
              onClick={() => handleExport(fmt)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border gg-border text-xs font-semibold hover:bg-slate-500/10 uppercase"
            >
              <Download className="w-3.5 h-3.5" />
              {fmt}
            </button>
          ))}
        </div>
      </div>
      {exportErr && <NoticeBanner tone="warning" title="Export Permission Required" message={exportErr} />}

      {/* Metrics Row */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard label="Model & Version" value={forecast?.model_name || activeMeta?.model_name} subtitle={forecast?.model_version || 'v5.2-ml-1.0'} />
        <KpiCard label="Test MAE" value={tm.mae !== undefined ? Number(tm.mae).toFixed(2) : null} unit={forecast?.units} subtitle="Held-out chronological test split" />
        <KpiCard label="Test RMSE" value={tm.rmse !== undefined ? Number(tm.rmse).toFixed(2) : null} unit={forecast?.units} subtitle={`Slice RMSE: ${forecast?.slice_metrics?.slice_rmse ?? 'Unavailable'}`} />
        <KpiCard label="Test R²" value={tm.r2 !== undefined ? Number(tm.r2).toFixed(4) : null} subtitle="Higher approaches 1.0" />
        <KpiCard
          label="Empirical P10–P90 Cov."
          value={cov.test_coverage !== undefined ? (Number(cov.test_coverage) * 100).toFixed(2) : null}
          unit="%"
          subtitle={cov.daylight_test_coverage !== undefined ? `Daylight-only: ${(Number(cov.daylight_test_coverage) * 100).toFixed(2)}%` : 'Measured test coverage'}
        />
      </div>

      {/* Main Forecast + Interval Chart */}
      {loading ? (
        <LoadingState label={`Evaluating EnergyPredictor('${taskId}') on held-out split...`} />
      ) : forecast ? (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
          <div className="gg-card p-4 xl:col-span-2">
            <h3 className="text-sm font-semibold mb-1">
              Actual vs. Predicted P50 & Conformal [P10, P90] ({forecast.units})
            </h3>
            <p className="text-xs gg-muted mb-3">
              Origin: `{forecast.data_origin}` · SHA-256 Prefix: `{activeMeta?.artifact_sha256}`
            </p>
            <div className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={forecast.series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                  <XAxis dataKey="timestamp" tick={{ fontSize: 10 }} tickFormatter={(v) => String(v).slice(5, 16)} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Area type="monotone" dataKey="p90" name="P90 Upper" stroke="none" fill="#38bdf8" fillOpacity={0.14} />
                  <Area type="monotone" dataKey="p10" name="P10 Lower" stroke="none" fill="#0f172a" fillOpacity={0.05} />
                  <Line type="monotone" dataKey="actual" name={`Actual (${forecast.units})`} stroke="#10b981" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="p50" name={`Predicted P50 (${forecast.units})`} stroke="#0ea5e9" strokeWidth={2} dot={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="gg-card p-4">
            <h3 className="text-sm font-semibold mb-1">Prediction Residuals (Actual − P50)</h3>
            <p className="text-xs gg-muted mb-3">Slice MAE: {forecast.slice_metrics.slice_mae ?? 'Unavailable'} {forecast.units}</p>
            <div className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={forecast.series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.35} />
                  <XAxis dataKey="timestamp" tick={{ fontSize: 10 }} tickFormatter={(v) => String(v).slice(11, 16)} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="residual" name={`Residual (${forecast.units})`} fill="#f59e0b" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      ) : (
        <NoticeBanner tone="danger" title="Forecast Unavailable" message="Failed fetching forecast series from backend." />
      )}

      {/* Registry Comparison + Anomaly Detection */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="gg-card p-4">
          <h3 className="text-sm font-semibold mb-3">Verified ML Model Registry ({models.length} Active Tasks)</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="gg-muted border-b gg-border">
                <tr>
                  <th className="py-2 pr-2">Task ID</th>
                  <th className="py-2 pr-2">Model</th>
                  <th className="py-2 pr-2">Units</th>
                  <th className="py-2 pr-2">Test R²</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y gg-border">
                {models.map((m) => (
                  <tr key={m.task_id} className="cursor-pointer hover:bg-slate-500/10" onClick={() => setTaskId(m.task_id)}>
                    <td className="py-1.5 pr-2 font-mono">{m.task_id}</td>
                    <td className="py-1.5 pr-2">{m.model_name}</td>
                    <td className="py-1.5 pr-2">{m.units}</td>
                    <td className="py-1.5 pr-2 font-mono">
                      {m.test_metrics?.r2 !== undefined ? Number(m.test_metrics.r2).toFixed(3) : 'N/A'}
                    </td>
                    <td className="py-1.5">
                      <Badge tone={m.readiness_status === 'READY' ? 'success' : 'warning'}>{m.readiness_status}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="gg-card p-4">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h3 className="text-sm font-semibold">Battery Microgrid Anomaly Detection (`anomaly_battery_microgrid`)</h3>
              <p className="text-xs gg-muted">Two-stage Statistical Z-score + Isolation Forest scoring</p>
            </div>
            {anomaly && (
              <Badge tone={Number(anomaly.anomaly_count) > 0 ? 'warning' : 'success'}>
                {String(anomaly.anomaly_count)} flagged / {String(anomaly.rows_evaluated)} rows
              </Badge>
            )}
          </div>
          {anomaly ? (
            <div className="overflow-x-auto max-h-64">
              <table className="w-full text-xs text-left">
                <thead className="gg-muted border-b gg-border">
                  <tr>
                    <th className="py-1.5 pr-2">Timestamp</th>
                    <th className="py-1.5 pr-2">Score</th>
                    <th className="py-1.5 pr-2">Severity</th>
                    <th className="py-1.5">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y gg-border">
                  {((anomaly.records || []) as Array<Record<string, unknown>>).slice(0, 12).map((r, idx) => (
                    <tr key={idx}>
                      <td className="py-1.5 pr-2 font-mono">{String(r.timestamp)}</td>
                      <td className="py-1.5 pr-2 font-mono">{Number(r.anomaly_score).toFixed(3)}</td>
                      <td className="py-1.5 pr-2">
                        <Badge tone={r.anomaly_flag ? 'danger' : 'neutral'}>{String(r.severity)}</Badge>
                      </td>
                      <td className="py-1.5">{String(r.reason)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs gg-muted">Loading anomaly telemetry...</p>
          )}
        </div>
      </div>
    </div>
  );
};
