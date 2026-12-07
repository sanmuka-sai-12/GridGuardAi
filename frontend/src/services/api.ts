/** Centralized typed API client with Bearer JWT handling, error parsing, cancellation & blob export (UI-13). */

const TOKEN_KEY = 'gridguard_access_token';

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_KEY);
    }
  } catch {
    // Ignore storage unavailability
  }
}

export class ApiRequestError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const resp = await fetch(path, { ...options, headers });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      detail = errBody?.detail || JSON.stringify(errBody);
    } catch {
      detail = await resp.text().catch(() => detail);
    }
    throw new ApiRequestError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export async function downloadReportExport(
  reportType: 'forecast' | 'scenario' | 'milp' | 'qaoa' | 'benchmark' | 'resilience',
  exportFormat: 'csv' | 'xlsx' | 'pdf',
  refId?: string | number | null,
): Promise<void> {
  const token = getStoredToken();
  if (!token) {
    throw new ApiRequestError(401, 'Sign in (Analyst, Operator, or Administrator) to export official reports.');
  }
  const params = new URLSearchParams({ report_type: reportType, export_format: exportFormat });
  if (refId !== undefined && refId !== null && String(refId).trim() !== '') {
    params.set('ref_id', String(refId));
  }
  const resp = await fetch(`/api/reports/export?${params.toString()}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!resp.ok) {
    let detail = `Export failed (${resp.status})`;
    try {
      const b = await resp.json();
      detail = b?.detail || detail;
    } catch {
      // keep status
    }
    throw new ApiRequestError(resp.status, detail);
  }
  const blob = await resp.blob();
  const disp = resp.headers.get('Content-Disposition') || '';
  const m = disp.match(/filename="([^"]+)"/);
  const fname = m ? m[1] : `GridGuardAI_${reportType}.${exportFormat}`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = fname;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
