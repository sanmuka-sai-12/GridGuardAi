import React from 'react';
import { AlertTriangle, CheckCircle2, Info, Loader2, ShieldAlert } from 'lucide-react';

export const Badge: React.FC<{
  tone?: 'neutral' | 'success' | 'warning' | 'danger' | 'info';
  children: React.ReactNode;
}> = ({ tone = 'neutral', children }) => {
  const styles: Record<string, string> = {
    neutral: 'bg-slate-500/15 text-slate-300 border-slate-500/30 dark:text-slate-300 text-slate-700',
    success: 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30',
    warning: 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30',
    danger: 'bg-rose-500/15 text-rose-700 dark:text-rose-400 border-rose-500/30',
    info: 'bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30',
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium ${styles[tone]}`}>
      {children}
    </span>
  );
};

export const KpiCard: React.FC<{
  label: string;
  value: string | number | null | undefined;
  unit?: string;
  subtitle?: string;
  badge?: React.ReactNode;
}> = ({ label, value, unit, subtitle, badge }) => {
  const display = value === null || value === undefined || value === '' ? 'Unavailable' : String(value);
  return (
    <div className="gg-card p-4 flex flex-col justify-between gap-2">
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-semibold uppercase tracking-wider gg-muted">{label}</span>
        {badge}
      </div>
      <div className="flex items-baseline gap-1.5">
        <span className="text-2xl font-bold font-mono tabular-nums tracking-tight">{display}</span>
        {unit && display !== 'Unavailable' && <span className="text-xs font-medium gg-muted">{unit}</span>}
      </div>
      {subtitle && <p className="text-xs gg-muted leading-snug">{subtitle}</p>}
    </div>
  );
};

export const NoticeBanner: React.FC<{
  tone?: 'info' | 'warning' | 'danger' | 'success';
  title: string;
  message: string;
}> = ({ tone = 'info', title, message }) => {
  const map = {
    info: { cls: 'border-sky-500/35 bg-sky-500/10 text-sky-700 dark:text-sky-300', Icon: Info },
    warning: { cls: 'border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300', Icon: AlertTriangle },
    danger: { cls: 'border-rose-500/35 bg-rose-500/10 text-rose-700 dark:text-rose-300', Icon: ShieldAlert },
    success: { cls: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300', Icon: CheckCircle2 },
  };
  const { cls, Icon } = map[tone];
  return (
    <div className={`rounded-lg border p-3.5 flex items-start gap-3 text-sm ${cls}`}>
      <Icon className="w-4 h-4 mt-0.5 shrink-0" />
      <div>
        <div className="font-semibold">{title}</div>
        <div className="text-xs opacity-90 mt-0.5">{message}</div>
      </div>
    </div>
  );
};

export const LoadingState: React.FC<{ label?: string }> = ({ label = 'Loading verified data...' }) => (
  <div className="gg-card p-10 flex items-center justify-center gap-3 gg-muted">
    <Loader2 className="w-5 h-5 animate-spin text-sky-500" />
    <span className="text-sm font-medium">{label}</span>
  </div>
);
