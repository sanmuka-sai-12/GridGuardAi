import React, { useEffect, useState } from 'react';
import { apiFetch } from '../services/api';
import { useAuth } from '../hooks/useAuth';
import { Badge, NoticeBanner } from '../components/common/StatusUI';

export const SettingsPage: React.FC = () => {
  const { user, theme, setTheme } = useAuth();
  const [caps, setCaps] = useState<Record<string, unknown> | null>(null);
  const [usersList, setUsersList] = useState<Array<Record<string, unknown>>>([]);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<Record<string, unknown>>('/api/auth/capabilities').then(setCaps).catch(() => {});
    if (user?.role === 'administrator') {
      apiFetch<{ users: Array<Record<string, unknown>> }>('/api/auth/users')
        .then((u) => setUsersList(u.users || []))
        .catch(() => {});
    }
  }, [user]);

  const changeRole = async (username: string, role: string) => {
    setMsg(null);
    try {
      await apiFetch(`/api/auth/users/${username}/role`, { method: 'PATCH', body: JSON.stringify({ role }) });
      setMsg(`Updated role of '${username}' to '${role}'.`);
      const u = await apiFetch<{ users: Array<Record<string, unknown>> }>('/api/auth/users');
      setUsersList(u.users || []);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Role update failed');
    }
  };

  return (
    <div className="space-y-6">
      {msg && <NoticeBanner tone="info" title="Access Control Update" message={msg} />}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="gg-card p-5 space-y-4">
          <h3 className="text-sm font-semibold">Workspace Display Preferences</h3>
          <div className="flex items-center justify-between gg-panel p-3 text-sm">
            <div>
              <div className="font-medium">Interface Theme</div>
              <div className="text-xs gg-muted">Synced to `gridguard.dashboard_preferences` when signed in</div>
            </div>
            <div className="flex gap-2">
              <button type="button" onClick={() => setTheme('dark')} className={`px-3 py-1 rounded text-xs font-semibold border ${theme === 'dark' ? 'bg-sky-600 text-white border-sky-500' : 'gg-border'}`}>
                Dark
              </button>
              <button type="button" onClick={() => setTheme('light')} className={`px-3 py-1 rounded text-xs font-semibold border ${theme === 'light' ? 'bg-sky-600 text-white border-sky-500' : 'gg-border'}`}>
                Light
              </button>
            </div>
          </div>

          <div className="gg-panel p-3 text-xs space-y-1.5">
            <div className="font-semibold">Current Session Permissions</div>
            {user ? (
              <>
                <div>User: <span className="font-mono">{user.username}</span> ({user.role})</div>
                <div className="flex flex-wrap gap-1 pt-1">
                  {user.permissions.map((p) => <Badge key={p} tone="info">{p}</Badge>)}
                </div>
              </>
            ) : (
              <div className="gg-muted">Anonymous read-only browse mode (`view`). Sign in via header for Operator/Analyst/Admin actions.</div>
            )}
          </div>
        </div>

        <div className="gg-card p-5 space-y-3">
          <h3 className="text-sm font-semibold">Role-Based Security Matrix (`UI-15`)</h3>
          <div className="space-y-2 text-xs">
            {caps?.roles
              ? Object.entries(caps.roles as Record<string, string[]>).map(([r, perms]) => (
                  <div key={r} className="gg-panel p-2.5 flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold uppercase">{r}</span>
                    <span className="gg-muted text-right">{perms.join(', ')}</span>
                  </div>
                ))
              : null}
          </div>
        </div>
      </div>

      {user?.role === 'administrator' && (
        <div className="gg-card p-4 space-y-3">
          <h3 className="text-sm font-semibold">Administrator User Role Management (`gridguard.users`)</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="gg-muted border-b gg-border">
                <tr>
                  <th className="py-2 pr-2">Username</th>
                  <th className="py-2 pr-2">Display Name</th>
                  <th className="py-2 pr-2">Role</th>
                  <th className="py-2">Update Role</th>
                </tr>
              </thead>
              <tbody className="divide-y gg-border">
                {usersList.map((u) => (
                  <tr key={String(u.username)}>
                    <td className="py-2 pr-2 font-mono">{String(u.username)}</td>
                    <td className="py-2 pr-2">{String(u.display_name)}</td>
                    <td className="py-2 pr-2"><Badge tone="info">{String(u.role)}</Badge></td>
                    <td className="py-2">
                      <select
                        value={String(u.role)}
                        onChange={(e) => changeRole(String(u.username), e.target.value)}
                        className="rounded border gg-border gg-panel px-2 py-1"
                      >
                        {['administrator', 'operator', 'analyst', 'viewer'].map((r) => (
                          <option key={r} value={r}>{r}</option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
