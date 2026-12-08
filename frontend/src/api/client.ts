import type { ApiErrorEnvelope, TokenPair } from '../types/api';

const BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
const TOKEN_STORAGE_KEY = 'invmind_tokens_v1';

export class ApiClientError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(message: string, status: number, code = 'API_ERROR', details?: unknown) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function getStoredTokens(): TokenPair | null {
  try {
    const raw = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as TokenPair;
    if (!parsed.access_token || !parsed.refresh_token) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function saveStoredTokens(tokens: TokenPair | null): void {
  if (!tokens) {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    return;
  }
  localStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify(tokens));
}

let refreshPromise: Promise<TokenPair | null> | null = null;
let onSessionExpiredCallback: (() => void) | null = null;

export function registerSessionExpiredHandler(cb: () => void): void {
  onSessionExpiredCallback = cb;
}

async function attemptTokenRefresh(): Promise<TokenPair | null> {
  if (refreshPromise) return refreshPromise;

  const current = getStoredTokens();
  if (!current?.refresh_token) return null;

  refreshPromise = (async () => {
    try {
      const resp = await fetch(`${BASE_URL}/api/v1/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: current.refresh_token }),
      });
      if (!resp.ok) {
        saveStoredTokens(null);
        return null;
      }
      const nextTokens = (await resp.json()) as TokenPair;
      saveStoredTokens(nextTokens);
      return nextTokens;
    } catch {
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

export function buildUrl(path: string, params?: Record<string, string | number | boolean | null | undefined>): string {
  const url = new URL(`${BASE_URL}${path}`, window.location.origin);
  if (params) {
    for (const [key, val] of Object.entries(params)) {
      if (val !== undefined && val !== null && val !== '') {
        url.searchParams.set(key, String(val));
      }
    }
  }
  return BASE_URL ? url.toString() : `${url.pathname}${url.search}`;
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  params?: Record<string, string | number | boolean | null | undefined>;
  auth?: boolean;
  isFormData?: boolean;
}

async function parseErrorResponse(resp: Response): Promise<ApiClientError> {
  try {
    const data = (await resp.json()) as Partial<ApiErrorEnvelope> & { detail?: string };
    if (data?.error?.message) {
      return new ApiClientError(
        data.error.message,
        resp.status,
        data.error.code || `HTTP_${resp.status}`,
        data.error.details
      );
    }
    if (typeof data?.detail === 'string') {
      return new ApiClientError(data.detail, resp.status);
    }
  } catch {
    // ignore JSON parse errors
  }
  return new ApiClientError(resp.statusText || 'Request failed', resp.status);
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, params, auth = true, isFormData = false } = options;
  const targetUrl = buildUrl(path, params);

  const makeHeaders = (token?: string): Record<string, string> => {
    const headers: Record<string, string> = {};
    if (!isFormData && body !== undefined) {
      headers['Content-Type'] = 'application/json';
    }
    if (auth && token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
    return headers;
  };

  const tokens = getStoredTokens();
  const payload =
    body === undefined ? undefined : isFormData ? (body as FormData) : JSON.stringify(body);

  let resp = await fetch(targetUrl, {
    method,
    headers: makeHeaders(tokens?.access_token),
    body: payload,
  });

  if (resp.status === 401 && auth && tokens?.refresh_token) {
    const refreshed = await attemptTokenRefresh();
    if (refreshed) {
      resp = await fetch(targetUrl, {
        method,
        headers: makeHeaders(refreshed.access_token),
        body: payload,
      });
    } else if (onSessionExpiredCallback) {
      onSessionExpiredCallback();
    }
  }

  if (!resp.ok) {
    throw await parseErrorResponse(resp);
  }

  if (resp.status === 204) {
    return undefined as T;
  }

  return (await resp.json()) as T;
}

export async function apiDownloadBlob(
  path: string,
  params?: Record<string, string | number | boolean | null | undefined>
): Promise<{ blob: Blob; filename: string }> {
  const tokens = getStoredTokens();
  const targetUrl = buildUrl(path, params);
  const resp = await fetch(targetUrl, {
    headers: tokens?.access_token ? { Authorization: `Bearer ${tokens.access_token}` } : {},
  });
  if (!resp.ok) {
    throw await parseErrorResponse(resp);
  }
  const disposition = resp.headers.get('Content-Disposition') || '';
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || 'invoice-document';
  return { blob: await resp.blob(), filename };
}
