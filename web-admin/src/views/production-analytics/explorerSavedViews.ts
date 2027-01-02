import type { ExplorerTable, ExplorerViewOptions, FactoryChartSpec } from '@/api/smartbi/factoryExplorer';

export interface ExplorerSavedView {
  id: string;
  name: string;
  spec: FactoryChartSpec;
  viewOptions?: ExplorerViewOptions;
  shared?: boolean;
  createdAt: number;
}

const URL_PARAM = 'fce';
const MAX_SAVED_VIEWS = 12;

function toBase64Url(str: string): string {
  const bytes = new TextEncoder().encode(str);
  let binary = '';
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function fromBase64Url(encoded: string): string {
  const padded = encoded.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(encoded.length / 4) * 4, '=');
  const binary = atob(padded);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return new TextDecoder().decode(bytes);
}

export function encodeSpecToUrlParam(spec: FactoryChartSpec): string {
  return toBase64Url(JSON.stringify(spec));
}

export function decodeSpecFromUrlParam(raw: string | null | undefined): FactoryChartSpec | null {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const parsed = JSON.parse(fromBase64Url(raw));
    if (
      !parsed || typeof parsed !== 'object'
      || parsed.version !== 1
      || typeof parsed.dataset !== 'string'
      || !parsed.x || typeof parsed.x.dimension !== 'string'
      || !Array.isArray(parsed.y) || !parsed.y.length
      || !parsed.filters || typeof parsed.filters !== 'object'
      || !parsed.sort || typeof parsed.sort !== 'object'
    ) {
      return null;
    }
    return parsed as FactoryChartSpec;
  } catch {
    return null;
  }
}

export function readSpecFromLocation(): FactoryChartSpec | null {
  if (typeof window === 'undefined') return null;
  try {
    const url = new URL(window.location.href);
    return decodeSpecFromUrlParam(url.searchParams.get(URL_PARAM));
  } catch {
    return null;
  }
}

export function writeSpecToLocation(spec: FactoryChartSpec): void {
  if (typeof window === 'undefined') return;
  try {
    const url = new URL(window.location.href);
    url.searchParams.set(URL_PARAM, encodeSpecToUrlParam(spec));
    window.history.replaceState(window.history.state, '', url.toString());
  } catch {
    // Ignore history API errors in restricted environments
  }
}

function storageKey(factoryId: string, dataset: string): string {
  return `cretas_fce_views_${factoryId}_${dataset}`;
}

export function loadSavedViews(factoryId: string, dataset: string): ExplorerSavedView[] {
  if (typeof window === 'undefined' || !factoryId || !dataset) return [];
  try {
    const raw = window.localStorage.getItem(storageKey(factoryId, dataset));
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is ExplorerSavedView =>
        Boolean(item && typeof item.id === 'string' && typeof item.name === 'string' && item.spec && typeof item.spec === 'object'),
    ).slice(0, MAX_SAVED_VIEWS);
  } catch {
    return [];
  }
}

export function syncSavedViewsCache(
  factoryId: string,
  dataset: string,
  views: ExplorerSavedView[],
): void {
  if (typeof window === 'undefined' || !factoryId || !dataset) return;
  try {
    window.localStorage.setItem(storageKey(factoryId, dataset), JSON.stringify(views.slice(0, MAX_SAVED_VIEWS)));
  } catch {
    // Ignore quota / privacy mode errors
  }
}

export function saveNamedView(
  factoryId: string,
  dataset: string,
  name: string,
  spec: FactoryChartSpec,
  viewOptions?: ExplorerViewOptions,
): ExplorerSavedView[] {
  const trimmed = name.trim().slice(0, 32);
  if (!trimmed || !factoryId || !dataset || typeof window === 'undefined') {
    return loadSavedViews(factoryId, dataset);
  }
  const existing = loadSavedViews(factoryId, dataset).filter(v => v.name !== trimmed);
  const entry: ExplorerSavedView = {
    id: `view_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
    name: trimmed,
    spec: JSON.parse(JSON.stringify(spec)),
    ...(viewOptions ? { viewOptions: JSON.parse(JSON.stringify(viewOptions)) } : {}),
    createdAt: Date.now(),
  };
  const next = [entry, ...existing].slice(0, MAX_SAVED_VIEWS);
  try {
    window.localStorage.setItem(storageKey(factoryId, dataset), JSON.stringify(next));
  } catch {
    // Ignore quota / privacy mode errors
  }
  return next;
}

export function deleteSavedView(factoryId: string, dataset: string, id: string): ExplorerSavedView[] {
  const next = loadSavedViews(factoryId, dataset).filter(v => v.id !== id);
  if (typeof window !== 'undefined' && factoryId && dataset) {
    try {
      window.localStorage.setItem(storageKey(factoryId, dataset), JSON.stringify(next));
    } catch {
      // Ignore storage errors
    }
  }
  return next;
}

function escapeCsvCell(value: unknown): string {
  if (value == null) return '';
  const str = typeof value === 'boolean' ? (value ? 'true' : 'false') : String(value);
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function buildExplorerCsv(table: ExplorerTable): string {
  const header = table.columns.map(c => escapeCsvCell(c.label)).join(',');
  const lines = table.rows.map(row =>
    table.columns.map(col => escapeCsvCell(row[col.key])).join(','),
  );
  return `\uFEFF${[header, ...lines].join('\r\n')}`;
}

export function triggerDownload(filename: string, payload: Blob | string): void {
  if (typeof document === 'undefined') return;
  const link = document.createElement('a');
  let revokeUrl: string | null = null;
  if (typeof payload === 'string') {
    link.href = payload;
  } else {
    revokeUrl = URL.createObjectURL(payload);
    link.href = revokeUrl;
  }
  link.download = filename;
  link.rel = 'noopener';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  if (revokeUrl) {
    setTimeout(() => URL.revokeObjectURL(revokeUrl!), 500);
  }
}
