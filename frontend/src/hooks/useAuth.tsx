import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiFetch, getStoredToken, setStoredToken } from '../services/api';
import type { AuthUser, JobStatusRecord } from '../types/gridguard';

interface AuthContextValue {
  user: AuthUser | null;
  theme: 'dark' | 'light';
  toggleTheme: () => void;
  setTheme: (next: 'dark' | 'light') => void;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, password: string, displayName: string) => Promise<void>;
  logout: () => Promise<void>;
  hasPermission: (perm: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [theme, setThemeState] = useState<'dark' | 'light'>(() => {
    try {
      const saved = window.localStorage.getItem('gridguard_theme');
      return saved === 'light' ? 'light' : 'dark';
    } catch {
      return 'dark';
    }
  });

  useEffect(() => {
    const html = document.documentElement;
    if (theme === 'dark') html.classList.add('dark');
    else html.classList.remove('dark');
    try {
      window.localStorage.setItem('gridguard_theme', theme);
    } catch {
      // ignore
    }
  }, [theme]);

  useEffect(() => {
    const tok = getStoredToken();
    if (!tok) return;
    apiFetch<AuthUser>('/api/auth/me')
      .then((u) => {
        setUser(u);
        apiFetch<{ theme: 'dark' | 'light' }>('/api/preferences')
          .then((p) => {
            if (p.theme === 'dark' || p.theme === 'light') setThemeState(p.theme);
          })
          .catch(() => {});
      })
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      });
  }, []);

  const setTheme = useCallback(
    (next: 'dark' | 'light') => {
      setThemeState(next);
      if (getStoredToken()) {
        apiFetch('/api/preferences', {
          method: 'PUT',
          body: JSON.stringify({ theme: next, default_subnet: 'LV1.101', default_horizon_hours: 24, prefs_json: {} }),
        }).catch(() => {});
      }
    },
    [],
  );

  const toggleTheme = useCallback(() => {
    setTheme(theme === 'dark' ? 'light' : 'dark');
  }, [theme, setTheme]);

  const login = useCallback(async (username: string, password: string) => {
    const resp = await apiFetch<{ access_token: string; user: AuthUser }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    setStoredToken(resp.access_token);
    setUser(resp.user);
  }, []);

  const register = useCallback(
    async (username: string, password: string, displayName: string) => {
      await apiFetch('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({ username, password, display_name: displayName, role: 'viewer' }),
      });
      await login(username, password);
    },
    [login],
  );

  const logout = useCallback(async () => {
    try {
      if (getStoredToken()) {
        await apiFetch('/api/auth/logout', { method: 'POST' });
      }
    } catch {
      // ignore logout error
    } finally {
      setStoredToken(null);
      setUser(null);
    }
  }, []);

  const hasPermission = useCallback(
    (perm: string) => {
      if (!user) return perm === 'view';
      return user.permissions.includes(perm);
    },
    [user],
  );

  return (
    <AuthContext.Provider value={{ user, theme, toggleTheme, setTheme, login, register, logout, hasPermission }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}

export async function pollJobUntilDone(
  jobId: string,
  onUpdate?: (job: JobStatusRecord) => void,
  maxWaitMs = 90_000,
): Promise<JobStatusRecord> {
  const started = Date.now();
  while (Date.now() - started < maxWaitMs) {
    const job = await apiFetch<JobStatusRecord>(`/api/jobs/${jobId}`);
    onUpdate?.(job);
    if (job.status === 'completed' || job.status === 'failed') {
      return job;
    }
    await new Promise((r) => setTimeout(r, 700));
  }
  throw new Error(`Async optimization job ${jobId} timed out after ${maxWaitMs / 1000}s.`);
}
