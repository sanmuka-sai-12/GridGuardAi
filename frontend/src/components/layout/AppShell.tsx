import React, { useState } from 'react';
import {
  Activity,
  Atom,
  BarChart3,
  Cpu,
  GitCompare,
  History,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  Moon,
  Network,
  Settings,
  ShieldCheck,
  Sliders,
  Sun,
  TrendingUp,
  X,
} from 'lucide-react';
import { useAuth } from '../../hooks/useAuth';
import type { NavTabId } from '../../types/gridguard';
import { Badge } from '../common/StatusUI';

interface NavItem {
  id: NavTabId;
  label: string;
  Icon: React.FC<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: 'Executive Overview', Icon: LayoutDashboard },
  { id: 'forecasting', label: 'AI Forecasting', Icon: TrendingUp },
  { id: 'digital_twin', label: 'Grid Digital Twin', Icon: Network },
  { id: 'scenarios', label: 'Scenario Simulation', Icon: Sliders },
  { id: 'milp', label: 'Classical MILP', Icon: Cpu },
  { id: 'quantum', label: 'Quantum QUBO / QAOA', Icon: Atom },
  { id: 'comparison', label: 'MILP vs Quantum', Icon: GitCompare },
  { id: 'resilience', label: 'Resilience Analytics', Icon: ShieldCheck },
  { id: 'history', label: 'Experiment History', Icon: History },
  { id: 'monitoring', label: 'System Monitoring', Icon: Activity },
  { id: 'settings', label: 'Settings & Access', Icon: Settings },
];

export const AppShell: React.FC<{
  activeTab: NavTabId;
  onSelectTab: (tab: NavTabId) => void;
  children: React.ReactNode;
}> = ({ activeTab, onSelectTab, children }) => {
  const { user, theme, toggleTheme, login, register, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [authError, setAuthError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setBusy(true);
    try {
      if (authMode === 'login') {
        await login(username, password);
      } else {
        await register(username, password, displayName || username);
      }
      setAuthModalOpen(false);
      setPassword('');
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 gg-card rounded-none border-y-0 border-l-0 flex flex-col transition-transform lg:static lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="p-4 border-b gg-border flex items-center justify-between">
          <div>
            <div className="flex items-center gap-2 font-bold text-base tracking-tight">
              <BarChart3 className="w-5 h-5 text-sky-500" />
              <span>GridGuardAI</span>
            </div>
            <p className="text-[11px] gg-muted mt-0.5">v5.2 Hybrid Resilience Decision-Support</p>
          </div>
          <button type="button" className="lg:hidden p-1 gg-muted" onClick={() => setMobileOpen(false)}>
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto p-2.5 space-y-1">
          {NAV_ITEMS.map(({ id, label, Icon }) => {
            const active = activeTab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => {
                  onSelectTab(id);
                  setMobileOpen(false);
                }}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors text-left ${
                  active
                    ? 'bg-sky-500/15 text-sky-600 dark:text-sky-400 border border-sky-500/30'
                    : 'gg-muted hover:bg-slate-500/10'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{label}</span>
              </button>
            );
          })}
        </nav>

        <div className="p-3 border-t gg-border text-xs space-y-2">
          <div className="gg-panel p-2.5">
            <div className="font-semibold">Decision-Support Boundary</div>
            <div className="gg-muted mt-0.5 leading-snug">
              Offline simulation & optimization only. Zero live SCADA/QPU hardware actuation.
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 gg-card rounded-none border-t-0 border-x-0 px-4 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              className="lg:hidden p-1.5 rounded-md border gg-border"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="w-5 h-5" />
            </button>
            <h1 className="text-base sm:text-lg font-semibold tracking-tight">
              {NAV_ITEMS.find((n) => n.id === activeTab)?.label}
            </h1>
            <span className="hidden md:inline-flex">
              <Badge tone="info">Data: v5.2 · ML: M0–M11 · DT: LV1.101 · QAOA: Aer Sim</Badge>
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={toggleTheme}
              className="p-2 rounded-lg border gg-border hover:bg-slate-500/10"
              title="Toggle light/dark theme"
              aria-label="Toggle theme"
            >
              {theme === 'dark' ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-slate-700" />}
            </button>

            {user ? (
              <div className="flex items-center gap-2">
                <Badge tone="success">
                  {user.username} ({user.role})
                </Badge>
                <button
                  type="button"
                  onClick={logout}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border gg-border text-xs font-medium hover:bg-slate-500/10"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Sign Out</span>
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setAuthModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-600 text-white text-xs font-semibold hover:bg-sky-500"
              >
                <Lock className="w-3.5 h-3.5" />
                Sign In
              </button>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-[1600px] w-full mx-auto space-y-6">{children}</main>
      </div>

      {/* Authentication Modal */}
      {authModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="gg-card w-full max-w-md p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold">{authMode === 'login' ? 'Sign In to GridGuardAI' : 'Register Viewer Account'}</h2>
              <button type="button" onClick={() => setAuthModalOpen(false)} className="p-1 gg-muted">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-xs gg-muted">
              Role-based access controls execution (`Operator`/`Administrator`) and official report export (`Analyst`+).
              Self-registered users receive read-only `viewer` permissions.
            </p>
            {authError && <div className="rounded-md bg-rose-500/15 border border-rose-500/30 p-2.5 text-xs text-rose-400">{authError}</div>}
            <form onSubmit={handleAuthSubmit} className="space-y-3">
              <div>
                <label className="block text-xs font-medium mb-1">Username</label>
                <input
                  type="text"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className="w-full rounded-lg border gg-border gg-panel px-3 py-2 text-sm"
                  placeholder="username"
                />
              </div>
              {authMode === 'register' && (
                <div>
                  <label className="block text-xs font-medium mb-1">Display Name</label>
                  <input
                    type="text"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    className="w-full rounded-lg border gg-border gg-panel px-3 py-2 text-sm"
                    placeholder="Energy Researcher"
                  />
                </div>
              )}
              <div>
                <label className="block text-xs font-medium mb-1">Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border gg-border gg-panel px-3 py-2 text-sm"
                  placeholder="••••••••"
                />
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full py-2 rounded-lg bg-sky-600 text-white text-sm font-semibold hover:bg-sky-500 disabled:opacity-50"
              >
                {busy ? 'Authenticating...' : authMode === 'login' ? 'Sign In' : 'Create Viewer Account'}
              </button>
            </form>
            <div className="text-center text-xs gg-muted">
              {authMode === 'login' ? (
                <button type="button" onClick={() => setAuthMode('register')} className="text-sky-500 hover:underline">
                  Need a Viewer account? Register here
                </button>
              ) : (
                <button type="button" onClick={() => setAuthMode('login')} className="text-sky-500 hover:underline">
                  Already have credentials? Sign in
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
