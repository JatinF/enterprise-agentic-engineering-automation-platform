import type { ZodType, ZodTypeDef } from 'zod';
import { getSettings, updateSettings } from './settings';
import { mockRequest } from './mocks';

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public body?: unknown,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export class ValidationError extends Error {
  constructor(
    public path: string,
    public issues: string,
  ) {
    super(`Unexpected response shape from ${path}: ${issues}`);
    this.name = 'ValidationError';
  }
}

/** Tracks whether the last request was served from synthetic data. */
let servedFromMocks = false;
const mockListeners = new Set<(v: boolean) => void>();
function setServedFromMocks(v: boolean) {
  if (v !== servedFromMocks) {
    servedFromMocks = v;
    mockListeners.forEach((l) => l(v));
  }
}
export function isServingMocks() {
  return servedFromMocks || getSettings().useMocks;
}
export function subscribeMockState(l: (v: boolean) => void) {
  mockListeners.add(l);
  return () => mockListeners.delete(l);
}

export const SESSION_EXPIRED_EVENT = 'siliconforge:session-expired';

export function buildUrl(path: string): string {
  const base = getSettings().apiBaseUrl.replace(/\/+$/, '');
  return `${base}${path}`;
}

export function authHeaders(): Record<string, string> {
  const { token } = getSettings();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
  body?: unknown;
  signal?: AbortSignal;
}

export async function request<T>(
  path: string,
  schema: ZodType<T, ZodTypeDef, unknown>,
  opts: RequestOptions = {},
): Promise<T> {
  const settings = getSettings();
  const method = opts.method ?? 'GET';
  let data: unknown;

  if (settings.useMocks) {
    data = await mockRequest(method, path, opts.body);
    setServedFromMocks(true);
  } else {
    let res: Response;
    try {
      res = await fetch(buildUrl(path), {
        method,
        signal: opts.signal,
        headers: {
          Accept: 'application/json',
          ...(opts.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
          ...authHeaders(),
        },
        body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      });
    } catch (err) {
      if ((err as Error).name === 'AbortError') throw err;
      if (settings.fallbackToMocks) {
        data = await mockRequest(method, path, opts.body);
        setServedFromMocks(true);
        return parse(path, schema, data);
      }
      throw new ApiError(`Backend unreachable: ${(err as Error).message}`, 0);
    }

    // Endpoints the backend does not implement yet fall back to synthetic data.
    if ((res.status === 404 || res.status === 501) && settings.fallbackToMocks) {
      data = await mockRequest(method, path, opts.body);
      setServedFromMocks(true);
      return parse(path, schema, data);
    }

    const text = await res.text();
    let body: unknown = undefined;
    try {
      body = text ? JSON.parse(text) : undefined;
    } catch {
      body = text;
    }
    if (res.status === 401) {
      updateSettings({ token: '' });
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
      throw new ApiError('Session expired or token invalid', 401, body);
    }
    if (!res.ok) {
      const detail =
        body && typeof body === 'object' && 'detail' in body ? String((body as { detail: unknown }).detail) : res.statusText;
      throw new ApiError(`${res.status} ${detail}`, res.status, body);
    }
    setServedFromMocks(false);
    data = body;
  }
  return parse(path, schema, data);
}

function parse<T>(path: string, schema: ZodType<T, ZodTypeDef, unknown>, data: unknown): T {
  const result = schema.safeParse(data);
  if (!result.success) {
    throw new ValidationError(
      path,
      result.error.issues
        .slice(0, 3)
        .map((i) => `${i.path.join('.') || '(root)'}: ${i.message}`)
        .join('; '),
    );
  }
  return result.data;
}
