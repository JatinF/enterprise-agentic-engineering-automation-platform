export type Theme = 'light' | 'dark' | 'system';

export interface AppSettings {
  apiBaseUrl: string;
  token: string;
  username: string;
  theme: Theme;
  /** Force synthetic data regardless of backend reachability. */
  useMocks: boolean;
  /** Fall back to synthetic data when the backend is unreachable. */
  fallbackToMocks: boolean;
}

const KEY = 'siliconforge.settings.v1';

export const envUseMocks = import.meta.env.VITE_USE_MOCKS === 'true';

export const defaultSettings: AppSettings = {
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL ?? '',
  token: '',
  username: '',
  theme: 'system',
  useMocks: envUseMocks,
  fallbackToMocks: true,
};

type Listener = (s: AppSettings) => void;
const listeners = new Set<Listener>();
let current: AppSettings = load();

function load(): AppSettings {
  try {
    const raw = typeof localStorage !== 'undefined' ? localStorage.getItem(KEY) : null;
    if (!raw) return { ...defaultSettings };
    const parsed = JSON.parse(raw) as Partial<AppSettings>;
    const merged = { ...defaultSettings, ...parsed };
    if (envUseMocks) merged.useMocks = true;
    return merged;
  } catch {
    return { ...defaultSettings };
  }
}

export function getSettings(): AppSettings {
  return current;
}

export function updateSettings(patch: Partial<AppSettings>): AppSettings {
  current = { ...current, ...patch };
  try {
    localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    /* storage unavailable */
  }
  listeners.forEach((l) => l(current));
  return current;
}

export function subscribeSettings(l: Listener): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}

export function resetSettingsForTests() {
  current = { ...defaultSettings };
  listeners.forEach((l) => l(current));
}
