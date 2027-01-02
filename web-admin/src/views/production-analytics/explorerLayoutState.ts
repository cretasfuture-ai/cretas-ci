import type { ExplorerViewOptions } from '@/api/smartbi/factoryExplorer';
import type { ExplorerDiffPill } from './explorerChartInsights';

export type ExplorerAiLayout = 'right' | 'bottom' | 'canvas' | 'hidden';
export type ExplorerRailTab = 'analysis' | 'chat';

export interface ExplorerLayoutPrefs {
  mode: ExplorerAiLayout;
  lastOpenMode: Exclude<ExplorerAiLayout, 'hidden'>;
  rightWidth: number;
  bottomHeight: number;
}

export const RIGHT_MIN = 340;
export const RIGHT_MAX = 620;
export const RIGHT_DEFAULT = 400;
export const BOTTOM_MIN = 220;
export const BOTTOM_MAX = 480;
export const BOTTOM_DEFAULT = 300;
export const LAYOUT_STORAGE_KEY = 'cretas:fce:layout:v1';

const VALID_MODES = new Set<ExplorerAiLayout>(['right', 'bottom', 'canvas', 'hidden']);

export function clampRightWidth(width: number): number {
  if (!Number.isFinite(width)) return RIGHT_DEFAULT;
  return Math.max(RIGHT_MIN, Math.min(RIGHT_MAX, Math.round(width)));
}

export function clampBottomHeight(height: number): number {
  if (!Number.isFinite(height)) return BOTTOM_DEFAULT;
  return Math.max(BOTTOM_MIN, Math.min(BOTTOM_MAX, Math.round(height)));
}

export function defaultLayoutPrefs(): ExplorerLayoutPrefs {
  return {
    mode: 'right',
    lastOpenMode: 'right',
    rightWidth: RIGHT_DEFAULT,
    bottomHeight: BOTTOM_DEFAULT,
  };
}

export function loadLayoutPrefs(): ExplorerLayoutPrefs {
  const fallback = defaultLayoutPrefs();
  if (typeof localStorage === 'undefined') return fallback;
  try {
    const raw = localStorage.getItem(LAYOUT_STORAGE_KEY);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as {
      mode?: ExplorerAiLayout;
      lastOpenMode?: ExplorerAiLayout;
      rightWidth?: number;
      bottomHeight?: number;
    };
    const mode = parsed.mode && VALID_MODES.has(parsed.mode) ? parsed.mode : 'right';
    const lastOpenMode: Exclude<ExplorerAiLayout, 'hidden'> =
      parsed.lastOpenMode && parsed.lastOpenMode !== 'hidden' && VALID_MODES.has(parsed.lastOpenMode)
        ? parsed.lastOpenMode
        : mode !== 'hidden' ? mode : 'right';
    return {
      mode,
      lastOpenMode,
      rightWidth: clampRightWidth(Number(parsed.rightWidth ?? RIGHT_DEFAULT)),
      bottomHeight: clampBottomHeight(Number(parsed.bottomHeight ?? BOTTOM_DEFAULT)),
    };
  } catch {
    return fallback;
  }
}

export function saveLayoutPrefs(prefs: ExplorerLayoutPrefs): void {
  if (typeof localStorage === 'undefined') return;
  try {
    const safe: ExplorerLayoutPrefs = {
      mode: VALID_MODES.has(prefs.mode) ? prefs.mode : 'right',
      lastOpenMode: VALID_MODES.has(prefs.lastOpenMode) ? prefs.lastOpenMode : 'right',
      rightWidth: clampRightWidth(prefs.rightWidth),
      bottomHeight: clampBottomHeight(prefs.bottomHeight),
    };
    localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(safe));
  } catch {
    // Ignore storage quota or private-mode errors
  }
}

export interface ViewDiffLabels {
  horizontal: string;
  dataLabels: string;
  meanLine: string;
  zoom: string;
  percentStack: string;
  pareto?: string;
  targetLine: string;
  on: string;
  off: string;
}

export function describeViewPatchDiff(
  prev: ExplorerViewOptions,
  next: ExplorerViewOptions,
  labels: ViewDiffLabels,
): ExplorerDiffPill[] {
  const pills: ExplorerDiffPill[] = [];
  const boolPairs: Array<[keyof ExplorerViewOptions, string]> = [
    ['horizontal', labels.horizontal],
    ['showDataLabels', labels.dataLabels],
    ['showMeanLine', labels.meanLine],
    ['enableZoom', labels.zoom],
    ['percentStack', labels.percentStack],
    ...(labels.pareto ? [['showPareto', labels.pareto] as [keyof ExplorerViewOptions, string]] : []),
  ];
  for (const [key, title] of boolPairs) {
    if (Boolean(prev[key]) !== Boolean(next[key])) {
      pills.push({ key: `view:${key}`, label: `${title} → ${next[key] ? labels.on : labels.off}` });
    }
  }
  const prevTarget = prev.targetLine ?? null;
  const nextTarget = next.targetLine ?? null;
  if (prevTarget !== nextTarget || (nextTarget != null && (prev.targetLabel ?? '') !== (next.targetLabel ?? ''))) {
    const valueText = nextTarget == null
      ? labels.off
      : `${next.targetLabel ? `${next.targetLabel} ` : ''}${new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(nextTarget)}`;
    pills.push({ key: 'view:targetLine', label: `${labels.targetLine} → ${valueText}` });
  }
  return pills;
}
