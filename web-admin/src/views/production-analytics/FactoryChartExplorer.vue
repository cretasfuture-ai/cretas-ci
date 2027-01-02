<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import { useRouter } from 'vue-router';
import {
  CompatAlert, CompatButton, CompatDrawer, CompatEmpty, CompatInput, CompatOption,
  CompatSelect, CompatTable, CompatTableColumn, CompatTag,
} from '@/components/compat';
import {
  aiEditFactoryExplorer, deleteFactoryExplorerView, drilldownFactoryExplorer, explainFactoryExplorer,
  getFactoryExplorerCatalog, listFactoryExplorerViews, queryFactoryExplorer, saveFactoryExplorerView,
  type ExplorerCatalogData, type ExplorerCostScope, type ExplorerDatasetKind, type ExplorerDrilldownData,
  type ExplorerExplainData, type ExplorerFocusTarget, type ExplorerPatch, type ExplorerQueryData,
  type ExplorerResponse, type ExplorerViewOptions, type FactoryChartSpec,
} from '@/api/smartbi/factoryExplorer';
import { i18n } from '@/i18n';
import echarts from '@/utils/echarts';
import {
  applySpecPatch, diffChangedControls, OTHERS_KEY, pushSpecHistory, sanitizeSpecForCatalog,
  smartChartTypePatch, type ExplorerControl,
} from './factoryChartExplorerState';
import { deriveExplorerTable, enhanceExplorerOption, formatExplorerCell, matchesPresetSpec } from './explorerChartEnhance';
import {
  buildExplorerAnalysis, buildExplorerStoryBeats, describeSpecDiff, formatExecutiveBrief,
  type ExplorerDiffPill, type ExplorerKpiCard, type ExplorerStoryBeat,
} from './explorerChartInsights';
import {
  buildExplorerCsv, deleteSavedView, loadSavedViews, readSpecFromLocation, saveNamedView,
  syncSavedViewsCache, triggerDownload, writeSpecToLocation, type ExplorerSavedView,
} from './explorerSavedViews';
import {
  BOTTOM_DEFAULT, clampBottomHeight, clampRightWidth, describeViewPatchDiff, loadLayoutPrefs,
  RIGHT_DEFAULT, saveLayoutPrefs, type ExplorerAiLayout, type ExplorerRailTab,
} from './explorerLayoutState';

interface ChatTurn {
  id: number;
  role: 'user' | 'assistant';
  text: string;
  displayedText: string;
  typing?: boolean;
  unsupported?: boolean;
  mode?: 'edit' | 'answer';
  diffs?: ExplorerDiffPill[];
  snapshotSpec?: FactoryChartSpec;
  snapshotView?: ExplorerViewOptions;
  focusTarget?: ExplorerFocusTarget;
  focusKey?: string | null;
  explainData?: ExplorerExplainData;
}

const router = useRouter();

const props = defineProps<{
  factoryId: string;
  dateRange: [string, string] | string[];
  defaultDatasetKind?: ExplorerDatasetKind;
  canViewPrice?: boolean;
}>();

const t = (key: string, params: Record<string, number> = {}) => i18n.global.t('common.chartExplorer.' + key, params);
const locale = computed(() => String(i18n.global.locale.value || ''));

const CHART_GLYPHS: Record<string, string> = {
  auto: '✦',
  bar: '▮',
  stacked_bar: '▤',
  line: '∿',
  combo: '◫',
  scatter: '⠿',
  heatmap: '▦',
};

const catalog = shallowRef<ExplorerCatalogData>();
const spec = shallowRef<FactoryChartSpec>();
const history = shallowRef<FactoryChartSpec[]>([]);
const queryData = shallowRef<ExplorerQueryData>();
const loading = ref(false);
const retryDataset = ref<string>();
const failure = ref('');
const showTable = ref(false);
const showFilters = ref(false);
const showMeanLine = ref(false);
const enableZoom = ref(false);
const showDataLabels = ref(false);
const horizontalBars = ref(false);
const percentStack = ref(false);
const showPareto = ref(false);
const targetLine = ref<number | null>(null);
const targetLabel = ref<string | null>(null);
const shareMenuOpen = ref(false);
const copiedBrief = ref(false);
let copiedBriefTimer: ReturnType<typeof setTimeout> | undefined;
const activeStoryId = ref<string | null>(null);
const touring = ref(false);
const tourIndex = ref(0);
const tourPaused = ref(false);
const tourBeatSeq = ref(0);
let tourTimer: ReturnType<typeof setInterval> | undefined;
let spotlightTimer: ReturnType<typeof setTimeout> | undefined;

const initialLayout = loadLayoutPrefs();
const aiLayout = ref<ExplorerAiLayout>(initialLayout.mode);
const lastOpenLayout = ref<Exclude<ExplorerAiLayout, 'hidden'>>(initialLayout.lastOpenMode);
const rightWidth = ref(initialLayout.rightWidth);
const bottomHeight = ref(initialLayout.bottomHeight);
const railTab = ref<ExplorerRailTab>('analysis');
const canvasControlsOpen = ref(false);
const expandedDiffTurnIds = ref<number[]>([]);
const draggingResize = ref<'right' | 'bottom' | null>(null);
let cleanupDragListeners: (() => void) | undefined;

watch([aiLayout, lastOpenLayout, rightWidth, bottomHeight], ([mode, lastOpenMode, rw, bh]) => {
  saveLayoutPrefs({ mode, lastOpenMode, rightWidth: rw, bottomHeight: bh });
});

function setAiLayout(next: ExplorerAiLayout) {
  aiLayout.value = next;
  if (next !== 'hidden') lastOpenLayout.value = next;
  void nextTick(() => activeChart?.resize());
}

function resetResize(axis: 'right' | 'bottom') {
  if (axis === 'right') rightWidth.value = RIGHT_DEFAULT;
  else bottomHeight.value = BOTTOM_DEFAULT;
  void nextTick(() => activeChart?.resize());
}

function startResize(axis: 'right' | 'bottom', event: PointerEvent) {
  event.preventDefault();
  cleanupDragListeners?.();
  draggingResize.value = axis;
  const startX = event.clientX;
  const startY = event.clientY;
  const startSize = axis === 'right' ? rightWidth.value : bottomHeight.value;
  const onMove = (ev: PointerEvent) => {
    if (axis === 'right') {
      rightWidth.value = clampRightWidth(startSize + (startX - ev.clientX));
    } else {
      bottomHeight.value = clampBottomHeight(startSize + (startY - ev.clientY));
    }
    activeChart?.resize();
  };
  const onUp = () => {
    draggingResize.value = null;
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    cleanupDragListeners = undefined;
    void nextTick(() => activeChart?.resize());
  };
  window.addEventListener('pointermove', onMove);
  window.addEventListener('pointerup', onUp);
  cleanupDragListeners = () => {
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    draggingResize.value = null;
  };
}

function currentViewOptions(): ExplorerViewOptions {
  return {
    horizontal: horizontalBars.value,
    showDataLabels: showDataLabels.value,
    showMeanLine: showMeanLine.value,
    enableZoom: enableZoom.value,
    percentStack: percentStack.value,
    showPareto: showPareto.value,
    targetLine: targetLine.value,
    targetLabel: targetLabel.value,
  };
}

function applyViewOptions(patch?: ExplorerViewOptions): ExplorerDiffPill[] {
  if (!patch || !Object.keys(patch).length) return [];
  const prev = currentViewOptions();
  if (typeof patch.horizontal === 'boolean') horizontalBars.value = patch.horizontal;
  if (typeof patch.showDataLabels === 'boolean') showDataLabels.value = patch.showDataLabels;
  if (typeof patch.showMeanLine === 'boolean') showMeanLine.value = patch.showMeanLine;
  if (typeof patch.enableZoom === 'boolean') enableZoom.value = patch.enableZoom;
  if (typeof patch.percentStack === 'boolean') percentStack.value = patch.percentStack;
  if (typeof patch.showPareto === 'boolean') showPareto.value = patch.showPareto;
  if ('targetLine' in patch) targetLine.value = patch.targetLine ?? null;
  if ('targetLabel' in patch) targetLabel.value = patch.targetLabel ?? null;
  return describeViewPatchDiff(prev, currentViewOptions(), {
    horizontal: t('horizontal'),
    dataLabels: t('dataLabels'),
    meanLine: t('meanLine'),
    zoom: t('zoom'),
    percentStack: t('percentStack'),
    pareto: t('pareto'),
    targetLine: t('targetLine'),
    on: t('switchOn'),
    off: t('switchOff'),
  });
}

function visibleDiffs(turn: ChatTurn): ExplorerDiffPill[] {
  const diffs = turn.diffs ?? [];
  if (diffs.length <= 2 || expandedDiffTurnIds.value.includes(turn.id)) return diffs;
  return diffs.slice(0, 2);
}

function toggleTurnDiffs(id: number) {
  expandedDiffTurnIds.value = expandedDiffTurnIds.value.includes(id)
    ? expandedDiffTurnIds.value.filter(v => v !== id)
    : [...expandedDiffTurnIds.value, id];
}
const tableEl = ref<HTMLElement>();
const chartCardEl = ref<HTMLElement>();
const isFullscreen = ref(false);

const savedViews = ref<ExplorerSavedView[]>([]);
const savePopoverOpen = ref(false);
const saveViewName = ref('');
const copiedLink = ref(false);
let copiedTimer: ReturnType<typeof setTimeout> | undefined;
const showMeNotice = ref('');
let showMeTimer: ReturnType<typeof setTimeout> | undefined;
let restoredFromUrl = false;

interface PendingPointAction {
  x: number;
  y: number;
  title: string;
  xValue: string;
  seriesValue?: string;
  seriesName?: string;
  params: Parameters<typeof drill>[0];
}
const pointAction = ref<PendingPointAction | null>(null);

const instruction = ref('');
const editing = ref(false);
const draftStage = ref(0);
let draftStageTimer: ReturnType<typeof setInterval> | undefined;

const highlightedControls = ref<ExplorerControl[]>([]);
let pulseTimer: ReturnType<typeof setTimeout> | undefined;
const lastDiffs = ref<ExplorerDiffPill[]>([]);
let diffTimer: ReturnType<typeof setTimeout> | undefined;

const chatTurns = ref<ChatTurn[]>([]);
const chatScrollEl = ref<HTMLElement>();
let turnSeq = 0;
const activeTypers = new Set<ReturnType<typeof setInterval>>();

const chartEl = ref<HTMLElement>();
let activeChart: echarts.ECharts | null = null;
let lastHighlightedIdx: number | null = null;

const drawer = ref(false);
const bucket = ref('');
const detail = shallowRef<ExplorerDrilldownData>();
const detailError = ref('');

let revision = 0;
let detailRevision = 0;

const prefersReducedMotion = () =>
  typeof window !== 'undefined' && Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);

const kind = computed<ExplorerDatasetKind>(() =>
  (catalog.value?.dataset === 'external_cost' ? 'cost' : props.defaultDatasetKind ?? 'production'));
const metricIds = computed(() => spec.value?.y.map(y => y.metric) ?? []);
const examples = computed(() => [1, 2, 3].map(n => t(kind.value + 'Example' + n)));

const resolvedChartType = computed(() => {
  const s = spec.value;
  if (!s) return 'bar';
  if (s.chartType !== 'auto') return s.chartType;
  if (s.seriesBy === 'cost_component') return 'stacked_bar';
  return s.x.dimension === 'date' ? 'line' : 'bar';
});

const categoryCount = computed(() => {
  const opt = queryData.value?.echartsOption as { xAxis?: { data?: unknown[] } | Array<{ data?: unknown[] }> } | undefined;
  const xAxis = Array.isArray(opt?.xAxis) ? opt?.xAxis[0] : opt?.xAxis;
  return Array.isArray(xAxis?.data) ? xAxis.data.length : 0;
});

const canShowOthers = computed(() => Boolean(
  spec.value?.topN && spec.value.x.dimension !== 'date'
  && resolvedChartType.value !== 'scatter' && resolvedChartType.value !== 'heatmap',
));
const canShowCompare = computed(() => Boolean(
  spec.value?.x.dimension === 'date' && spec.value.seriesBy === 'none'
  && ['bar', 'line', 'combo'].includes(resolvedChartType.value),
));
const canShowMeanLine = computed(() => ['bar', 'stacked_bar', 'line', 'combo'].includes(resolvedChartType.value));
const canShowHorizontal = computed(() => {
  const s = spec.value;
  if (!s) return false;
  const dual = s.y.length > 1 && resolvedChartType.value === 'combo';
  return !dual && (resolvedChartType.value === 'bar' || resolvedChartType.value === 'stacked_bar')
    && (s.y.length === 1 || s.seriesBy === 'cost_component' || resolvedChartType.value === 'stacked_bar');
});
const canShowLabels = computed(() => ['bar', 'stacked_bar', 'line', 'combo'].includes(resolvedChartType.value));
const nonCompSeriesCount = computed(() => {
  const list = (queryData.value?.echartsOption?.series as Array<{ isComparison?: boolean }> | undefined) ?? [];
  return list.filter(s => !s.isComparison).length;
});
const canShowPercentStack = computed(() => resolvedChartType.value === 'stacked_bar' && nonCompSeriesCount.value >= 2);
const canShowPareto = computed(() =>
  resolvedChartType.value === 'bar'
  && !horizontalBars.value
  && nonCompSeriesCount.value === 1
  && !metricIds.value[0]?.endsWith('_rate')
  && categoryCount.value >= 2,
);
const canShowZoom = computed(() =>
  ['bar', 'stacked_bar', 'line', 'combo'].includes(resolvedChartType.value) && categoryCount.value > 8 && !horizontalBars.value,
);
const canSwapDimensions = computed(() => {
  const s = spec.value;
  const c = catalog.value;
  if (!s || !c) return false;
  if (!['product', 'process', 'unit', 'month'].includes(s.seriesBy)) return false;
  const targetDim = s.seriesBy === 'month' ? 'date' : s.seriesBy;
  const targetSplit = s.x.dimension === 'date' ? 'month' : s.x.dimension;
  return c.dimensions.some(d => d.id === targetDim) && c.seriesBy.some(o => o.id === targetSplit);
});
const contextualPrompts = computed(() => {
  const s = spec.value;
  const c = catalog.value;
  if (!s || !c) return examples.value;
  const hasCostDs = c.datasets.some(d => d.id === 'external_cost') && s.dataset !== 'external_cost';
  const prompts: string[] = [];
  if (s.x.dimension === 'date') {
    if ((s.compareMode ?? 'none') === 'none' && s.seriesBy === 'none') prompts.push(t('promptComparePrev'));
    prompts.push(t('promptByProductTop8'));
    prompts.push(t('promptSummarize'));
  } else {
    prompts.push(t('promptSummarize'));
    if (!horizontalBars.value && (resolvedChartType.value === 'bar' || resolvedChartType.value === 'stacked_bar')) {
      prompts.push(t('promptHorizLabels'));
    }
    if (hasCostDs) prompts.push(t('promptCostPercent'));
    else if (analysis.value.kpis.some(k => k.id === 'peak' && k.xKey)) prompts.push(t('promptExcludePeak'));
    if (resolvedChartType.value !== 'scatter' && c.metrics.length >= 2) prompts.push(t('promptScatter'));
  }
  return Array.from(new Set([...prompts, ...examples.value])).slice(0, 3);
});

const activeFilterCount = computed(() => {
  const f = spec.value?.filters;
  if (!f) return 0;
  return (f.productTypeIds?.length ? 1 : 0)
    + (f.excludeProductTypeIds?.length ? 1 : 0)
    + (f.processNames?.length ? 1 : 0)
    + (f.excludeProcessNames?.length ? 1 : 0)
    + (f.onlyCosted ? 1 : 0);
});

interface FilterChip {
  key: string;
  label: string;
  exclude?: boolean;
  onRemove: () => void;
}

const activeFilterChips = computed<FilterChip[]>(() => {
  const s = spec.value;
  const c = catalog.value;
  if (!s || !c) return [];
  const f = s.filters;
  const pNames = Object.fromEntries(c.products.map(p => [p.code, p.name]));
  const chips: FilterChip[] = [];
  if (f.unit != null) {
    chips.push({
      key: `unit:${f.unit}`,
      label: `${t('unit')}: ${f.unit || t('unknownUnit')}`,
      onRemove: () => { void change({ filters: { unit: null } }); },
    });
  }
  for (const code of f.productTypeIds ?? []) {
    chips.push({
      key: `prod:${code}`,
      label: pNames[code] || code,
      onRemove: () => { void change({ filters: { productTypeIds: (f.productTypeIds ?? []).filter(id => id !== code) } }); },
    });
  }
  for (const code of f.excludeProductTypeIds ?? []) {
    chips.push({
      key: `exprod:${code}`,
      label: `${t('excludePrefix')}: ${pNames[code] || code}`,
      exclude: true,
      onRemove: () => {
        void change({ filters: { excludeProductTypeIds: (f.excludeProductTypeIds ?? []).filter(id => id !== code) } });
      },
    });
  }
  for (const name of f.processNames ?? []) {
    chips.push({
      key: `proc:${name}`,
      label: name,
      onRemove: () => { void change({ filters: { processNames: (f.processNames ?? []).filter(n => n !== name) } }); },
    });
  }
  for (const name of f.excludeProcessNames ?? []) {
    chips.push({
      key: `exproc:${name}`,
      label: `${t('excludePrefix')}: ${name}`,
      exclude: true,
      onRemove: () => {
        void change({ filters: { excludeProcessNames: (f.excludeProcessNames ?? []).filter(n => n !== name) } });
      },
    });
  }
  if (f.onlyCosted) {
    chips.push({
      key: 'onlyCosted',
      label: t('onlyCosted'),
      onRemove: () => { void change({ filters: { onlyCosted: false } }); },
    });
  }
  if (s.includeOthers && s.topN) {
    chips.push({
      key: 'includeOthers',
      label: t('includeOthers'),
      onRemove: () => { void change({ includeOthers: false }); },
    });
  }
  if (s.compareMode && s.compareMode !== 'none') {
    chips.push({
      key: `compare:${s.compareMode}`,
      label: `${t('compare')}: ${t(s.compareMode === 'yoy' ? 'compareYoy' : 'comparePrev')}`,
      onRemove: () => { void change({ compareMode: 'none' }); },
    });
  }
  if (targetLine.value != null) {
    chips.push({
      key: `target:${targetLine.value}`,
      label: `${targetLabel.value || t('targetLine')}: ${formatExplorerCell(targetLine.value)}`,
      onRemove: () => { targetLine.value = null; targetLabel.value = null; },
    });
  }
  return chips;
});

function clearAllFilters() {
  void change({
    includeOthers: false,
    compareMode: 'none',
    filters: {
      unit: null,
      productTypeIds: [],
      excludeProductTypeIds: [],
      processNames: [],
      excludeProcessNames: [],
      onlyCosted: false,
    },
  });
}

const derivedTable = computed(() => {
  const data = queryData.value;
  const c = catalog.value;
  if (data?.status !== 'ok' || !c) return { columns: [], rows: [] };
  const labels = Object.fromEntries([...c.dimensions, ...c.seriesBy, ...c.metrics].map(o => [o.id, o.label]));
  return deriveExplorerTable(data, labels);
});

const isEmptyChartResult = computed(() => {
  const d = queryData.value;
  if (!d) return false;
  if (d.status === 'empty') return true;
  if (d.status !== 'ok') return false;
  if ((d.xKeys?.length ?? 0) === 0) return true;
  const series = (d.echartsOption?.series as Array<{ data?: unknown[] }> | undefined) ?? [];
  return series.length === 0 || series.every(s => !Array.isArray(s.data) || s.data.every(v => v == null));
});

const coverage = computed(() => {
  const c = queryData.value?.coverage;
  if (!c) return '';
  return [
    c.totalRows != null && t('total', { n: c.totalRows }),
    c.validRows != null && t('valid', { n: c.validRows }),
    c.excludedUncosted != null && t('excluded', { n: c.excludedUncosted }), c.note,
  ].filter(Boolean).join(' · ');
});

const analysis = computed(() => buildExplorerAnalysis(queryData.value, spec.value, catalog.value, locale.value));
const storyBeats = computed(() => buildExplorerStoryBeats(queryData.value, analysis.value, spec.value, catalog.value, locale.value));
const activeStoryBeat = computed<ExplorerStoryBeat | null>(() => touring.value ? (storyBeats.value[tourIndex.value] ?? null) : null);

watch(queryData, () => {
  if (touring.value) stopTour();
});

// Smooth typewriter headline reveal
const displayedHeadline = ref('');
const typingHeadline = ref(false);
let headlineTimer: ReturnType<typeof setInterval> | undefined;

function stopHeadlineTyping() {
  if (headlineTimer !== undefined) {
    clearInterval(headlineTimer);
    headlineTimer = undefined;
  }
  typingHeadline.value = false;
}

watch(() => analysis.value.headline, text => {
  stopHeadlineTyping();
  if (!text) {
    displayedHeadline.value = '';
    return;
  }
  if (prefersReducedMotion()) {
    displayedHeadline.value = text;
    return;
  }
  const step = Math.max(1, Math.ceil(text.length / 32));
  let idx = 0;
  displayedHeadline.value = '';
  typingHeadline.value = true;
  headlineTimer = setInterval(() => {
    idx = Math.min(text.length, idx + step);
    displayedHeadline.value = text.slice(0, idx);
    if (idx >= text.length) stopHeadlineTyping();
  }, 18);
}, { immediate: true });

// Animated count-up values for KPI cards
const kpiDisplayValues = ref<Record<string, string>>({});
let kpiRaf = 0;

function formatAnimatedKpi(val: number, card: ExplorerKpiCard) {
  const num = new Intl.NumberFormat(undefined, { maximumFractionDigits: card.unit === '%' ? 1 : 2 }).format(val);
  if (card.unit === '¥') return `¥${num}`;
  if (card.unit === '%') return `${num}%`;
  return card.unit ? `${num} ${card.unit}` : num;
}

watch(() => analysis.value.kpis, cards => {
  if (kpiRaf) cancelAnimationFrame(kpiRaf);
  if (!cards.length) {
    kpiDisplayValues.value = {};
    return;
  }
  if (prefersReducedMotion()) {
    kpiDisplayValues.value = Object.fromEntries(cards.map(c => [c.id, c.formattedValue]));
    return;
  }
  const start = performance.now();
  const duration = 480;
  const tick = (now: number) => {
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - progress, 3);
    const next: Record<string, string> = {};
    for (const c of cards) {
      if (progress >= 1 || c.rawValue == null) {
        next[c.id] = c.formattedValue;
      } else {
        const prefix = c.formattedValue.startsWith('+') ? '+' : '';
        next[c.id] = prefix + formatAnimatedKpi(c.rawValue * eased, c);
      }
    }
    kpiDisplayValues.value = next;
    if (progress < 1) kpiRaf = requestAnimationFrame(tick);
  };
  kpiRaf = requestAnimationFrame(tick);
}, { immediate: true });

watch(showTable, visible => {
  if (visible) tableEl.value?.scrollIntoView({ block: 'nearest' });
}, { flush: 'post' });

function scrollChatToBottom() {
  void nextTick(() => {
    if (chatScrollEl.value) chatScrollEl.value.scrollTop = chatScrollEl.value.scrollHeight;
  });
}

function appendAssistantTurn(text: string, extra: Partial<ChatTurn> = {}) {
  const turn: ChatTurn = {
    id: ++turnSeq,
    role: 'assistant',
    text,
    displayedText: prefersReducedMotion() ? text : '',
    typing: !prefersReducedMotion() && Boolean(text),
    ...extra,
  };
  chatTurns.value = [...chatTurns.value, turn].slice(-20);
  scrollChatToBottom();
  if (!turn.typing || !text) return;
  const step = Math.max(1, Math.ceil(text.length / 36));
  let idx = 0;
  const timer = setInterval(() => {
    idx = Math.min(text.length, idx + step);
    const target = chatTurns.value.find(item => item.id === turn.id);
    if (!target) {
      clearInterval(timer);
      activeTypers.delete(timer);
      return;
    }
    target.displayedText = text.slice(0, idx);
    if (idx >= text.length) {
      target.typing = false;
      clearInterval(timer);
      activeTypers.delete(timer);
    }
    scrollChatToBottom();
  }, 18);
  activeTypers.add(timer);
}

function scopeText(scope?: ExplorerCostScope | null) {
  return scope?.note || scope?.reason || (scope && scope.status !== 'ok' ? scope.status : '');
}
function unwrap<T>(response: ExplorerResponse<T>): T {
  if (!response.success || !response.data) throw new Error(response.message || t('failed'));
  return response.data;
}
function errorMessage(error: unknown) {
  if (error instanceof Error && 'serverMessage' in error && typeof error.serverMessage === 'string') return error.serverMessage;
  return error instanceof Error ? error.message : t('failed');
}

function stopDraftStages() {
  if (draftStageTimer !== undefined) {
    clearInterval(draftStageTimer);
    draftStageTimer = undefined;
  }
  draftStage.value = 0;
}

function clearEditTimers() {
  clearTimeout(pulseTimer);
  stopDraftStages();
  highlightedControls.value = [];
  editing.value = false;
}

function recordDiff(prev: FactoryChartSpec, next: FactoryChartSpec) {
  if (!catalog.value) return [];
  const pills = describeSpecDiff(prev, next, catalog.value, locale.value);
  if (pills.length) {
    clearTimeout(diffTimer);
    lastDiffs.value = pills;
    diffTimer = setTimeout(() => { lastDiffs.value = []; }, 6500);
  }
  return pills;
}

function invalidate() {
  clearEditTimers();
  failure.value = '';
  drawer.value = false;
  pointAction.value = null;
  detailRevision++;
  detail.value = undefined;
  queryData.value = undefined;
  loading.value = true;
  return ++revision;
}

async function runQuery(next: FactoryChartSpec, result?: ExplorerQueryData | null, existingId?: number) {
  const id = existingId ?? invalidate();
  spec.value = next;
  writeSpecToLocation(next);
  try {
    if (!next.y.length) throw new Error(t('noMetrics'));
    const data = result ?? unwrap(await queryFactoryExplorer({ factoryId: props.factoryId, spec: next }));
    if (id !== revision) return;
    queryData.value = data;
    if (data.status === 'ok' && data.resolvedSpec) {
      spec.value = data.resolvedSpec;
      writeSpecToLocation(data.resolvedSpec);
    }
  } catch (error) {
    if (id === revision) failure.value = errorMessage(error);
  } finally {
    if (id === revision) loading.value = false;
  }
}

async function loadCatalog(dataset?: string, restore?: FactoryChartSpec, preloadedResult?: ExplorerQueryData | null) {
  const id = invalidate();
  retryDataset.value = dataset;
  catalog.value = undefined;
  spec.value = undefined;
  showTable.value = false;
  savePopoverOpen.value = false;
  instruction.value = '';
  lastDiffs.value = [];
  const [startDate, endDate] = props.dateRange;
  try {
    if (!props.factoryId || !startDate || !endDate) throw new Error(t('missingRange'));
    const urlSpec = !restore && !dataset && !restoredFromUrl ? readSpecFromLocation() : null;
    if (!restore && !dataset && !restoredFromUrl) restoredFromUrl = true;
    const requestedDataset = dataset ?? urlSpec?.dataset;
    const data = unwrap(await getFactoryExplorerCatalog({
      factoryId: props.factoryId, startDate, endDate, dataset: requestedDataset,
    }));
    if (id !== revision) return;
    const preferred = props.defaultDatasetKind === 'cost'
      ? data.datasets.find(d => d.id === 'external_cost')
      : data.datasets.find(d => d.id !== 'external_cost');
    if (!requestedDataset && preferred && preferred.id !== data.dataset) return loadCatalog(preferred.id);
    const metrics = data.metrics.filter(m => !m.requiresPrice || props.canViewPrice);
    const available = {
      ...data,
      metrics,
      presets: data.presets.filter(p => p.spec.y.every(y => metrics.some(m => m.id === y.metric))),
    };
    catalog.value = available;
    savedViews.value = loadSavedViews(props.factoryId, available.dataset);
    void listFactoryExplorerViews({ factoryId: props.factoryId, dataset: available.dataset })
      .then(res => {
        if (id !== revision) return;
        if (res.success && Array.isArray(res.data)) {
          savedViews.value = res.data;
          syncSavedViewsCache(props.factoryId, available.dataset, res.data);
        }
      })
      .catch(() => { /* fallback to local cache */ });
    const candidate = restore ?? (urlSpec && urlSpec.dataset === available.dataset ? urlSpec : data.defaultSpec);
    const reusable = preloadedResult?.status === 'ok' && preloadedResult.resolvedSpec?.dataset === available.dataset
      ? preloadedResult
      : undefined;
    await runQuery(sanitizeSpecForCatalog(candidate, available), reusable, id);
  } catch (error) {
    if (id === revision) failure.value = errorMessage(error);
  } finally {
    if (id === revision) loading.value = false;
  }
}

watch(() => [props.factoryId, ...props.dateRange, props.defaultDatasetKind, props.canViewPrice], () => {
  history.value = [];
  chatTurns.value = [];
  void loadCatalog();
}, { immediate: true });

function switchDataset(dataset: string) {
  if (!spec.value || spec.value.dataset === dataset) return;
  history.value = pushSpecHistory(history.value, spec.value);
  void loadCatalog(dataset);
}

function change(patch: ExplorerPatch, result?: ExplorerQueryData | null) {
  const current = spec.value;
  if (!current || !catalog.value) return;
  return replaceSpec(result?.resolvedSpec ?? applySpecPatch(current, patch), result);
}

function replaceSpec(next: FactoryChartSpec, result?: ExplorerQueryData | null) {
  const current = spec.value;
  if (!current) return;
  const changed = diffChangedControls(current, next);
  if (changed.length) {
    history.value = pushSpecHistory(history.value, current);
    recordDiff(current, next);
  }
  if (next.dataset !== current.dataset) return loadCatalog(next.dataset, next, result);
  return runQuery(next, result);
}

function undo() {
  const previous = history.value.at(-1);
  if (!previous) return;
  const current = spec.value;
  history.value = history.value.slice(0, -1);
  if (current) recordDiff(current, previous);
  if (previous.dataset !== catalog.value?.dataset) void loadCatalog(previous.dataset, previous);
  else void runQuery(previous);
}

function restoreTurnSnapshot(turn: ChatTurn) {
  if (turn.snapshotView) applyViewOptions(turn.snapshotView);
  if (turn.snapshotSpec) void replaceSpec(JSON.parse(JSON.stringify(turn.snapshotSpec)));
}

function changeMetrics(ids: string[]) {
  const current = spec.value;
  const available = catalog.value;
  if (!current || !available || !ids.length || ids.length > 3) return;
  const y = ids.map(metric => current.y.find(item => item.metric === metric) ?? {
    metric, axis: 'auto' as const, seriesType: 'auto' as const,
  });
  void change({ y });
}

function applyChartType(nextType: string) {
  const current = spec.value;
  const available = catalog.value;
  if (!current || !available) return;
  const patch = smartChartTypePatch(current, nextType, available);
  const autoAdjusted = Boolean(patch.y || patch.seriesBy || patch.x || patch.sort);
  if (autoAdjusted) {
    clearTimeout(showMeTimer);
    showMeNotice.value = t('showMeHint');
    showMeTimer = setTimeout(() => { showMeNotice.value = ''; }, 3600);
  }
  void change(patch);
}

async function commitSaveView() {
  const current = spec.value;
  if (!current || !catalog.value || !saveViewName.value.trim()) return;
  const name = saveViewName.value.trim();
  const opts = currentViewOptions();
  saveViewName.value = '';
  savePopoverOpen.value = false;
  try {
    const res = await saveFactoryExplorerView({
      factoryId: props.factoryId, dataset: catalog.value.dataset, name, spec: current, viewOptions: opts,
    });
    if (res.success && Array.isArray(res.data)) {
      savedViews.value = res.data;
      syncSavedViewsCache(props.factoryId, catalog.value.dataset, res.data);
      return;
    }
  } catch {
    // Fallback to local storage when DB unavailable
  }
  savedViews.value = saveNamedView(props.factoryId, catalog.value.dataset, name, current, opts);
}

async function removeSavedView(id: string) {
  if (!catalog.value) return;
  const ds = catalog.value.dataset;
  try {
    const res = await deleteFactoryExplorerView({ factoryId: props.factoryId, dataset: ds, id });
    if (res.success && Array.isArray(res.data)) {
      savedViews.value = res.data;
      syncSavedViewsCache(props.factoryId, ds, res.data);
      return;
    }
  } catch {
    // Fallback to local deletion
  }
  savedViews.value = deleteSavedView(props.factoryId, ds, id);
}

function applySavedView(sv: ExplorerSavedView) {
  if (!catalog.value) return;
  if (sv.viewOptions) applyViewOptions(sv.viewOptions);
  void replaceSpec(sanitizeSpecForCatalog(sv.spec, catalog.value));
}

function fmtIso(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function applyDatePreset(preset: '7d' | '30d' | 'thisMonth' | 'lastMonth' | '90d' | 'all') {
  const current = spec.value;
  if (!current) return;
  if (preset === 'all') {
    void change({ filters: { startDate: null, endDate: null } });
    return;
  }
  const end = new Date();
  let start = new Date(end);
  if (preset === '7d') start.setDate(end.getDate() - 6);
  else if (preset === '30d') start.setDate(end.getDate() - 29);
  else if (preset === '90d') start.setDate(end.getDate() - 89);
  else if (preset === 'thisMonth') start = new Date(end.getFullYear(), end.getMonth(), 1);
  else if (preset === 'lastMonth') {
    start = new Date(end.getFullYear(), end.getMonth() - 1, 1);
    const lastEnd = new Date(end.getFullYear(), end.getMonth(), 0);
    void change({ filters: { startDate: fmtIso(start), endDate: fmtIso(lastEnd) } });
    return;
  }
  void change({ filters: { startDate: fmtIso(start), endDate: fmtIso(end) } });
}

function goCostSetup() {
  void router.push({ name: 'ProductManagement' });
}

function filterByDriver(dimension: string, key: string) {
  const current = spec.value;
  if (!current) return;
  if (dimension === 'product') {
    void change({ filters: { productTypeIds: [key], excludeProductTypeIds: (current.filters.excludeProductTypeIds ?? []).filter(id => id !== key) } });
  } else if (dimension === 'process') {
    void change({ filters: { processNames: [key], excludeProcessNames: (current.filters.excludeProcessNames ?? []).filter(n => n !== key) } });
  }
}

async function explainPendingPoint() {
  const pa = pointAction.value;
  const current = queryData.value?.resolvedSpec ?? spec.value;
  if (!pa || !current) return;
  pointAction.value = null;
  if (aiLayout.value === 'hidden') setAiLayout(lastOpenLayout.value);
  railTab.value = 'chat';
  const promptText = `${t('explainPrefix')}${pa.title}`;
  chatTurns.value = [...chatTurns.value, { id: ++turnSeq, role: 'user' as const, text: promptText, displayedText: promptText }].slice(-20);
  scrollChatToBottom();
  editing.value = true;
  draftStage.value = 2;
  const id = revision;
  try {
    const res = await explainFactoryExplorer({
      factoryId: props.factoryId, spec: current, xValue: pa.xValue, seriesValue: pa.seriesValue,
    });
    if (id !== revision) return;
    if (res.success && res.data && res.data.status === 'ok') {
      appendAssistantTurn(res.data.headline || t('explainFailed'), {
        mode: 'answer',
        explainData: res.data,
        focusKey: pa.xValue,
      });
      scheduleAiSpotlight('none', pa.xValue, true);
    } else {
      appendAssistantTurn(res.data?.message || res.message || t('explainFailed'), { unsupported: true });
    }
  } catch (error) {
    if (id === revision) appendAssistantTurn(errorMessage(error) || t('explainFailed'), { unsupported: true });
  } finally {
    if (id === revision) {
      stopDraftStages();
      editing.value = false;
    }
  }
}

function swapDimensions() {
  const s = spec.value;
  if (!s || !canSwapDimensions.value) return;
  const nextDim = s.seriesBy === 'month' ? 'date' : s.seriesBy;
  const nextSplit = s.x.dimension === 'date' ? 'month' : s.x.dimension;
  void change({
    x: { dimension: nextDim, ...(s.seriesBy === 'month' ? { timeGrain: 'month' } : {}) },
    seriesBy: nextSplit,
    ...(nextDim === 'date' ? { includeOthers: false } : { compareMode: 'none' }),
  });
}

function changeTopN(val: number) {
  const s = spec.value;
  const nextTopN = val || null;
  if (!s) return;
  if (nextTopN && s.x.dimension !== 'date' && s.sort.by === 'x' && s.seriesBy !== 'unit') {
    void change({ topN: nextTopN, sort: { by: 'y', order: 'desc' } });
    return;
  }
  void change({ topN: nextTopN });
}

function stopTour() {
  if (tourTimer !== undefined) {
    clearInterval(tourTimer);
    tourTimer = undefined;
  }
  touring.value = false;
  tourPaused.value = false;
  tourIndex.value = 0;
  activeStoryId.value = null;
}

function scheduleTourTick() {
  if (tourTimer !== undefined) {
    clearInterval(tourTimer);
    tourTimer = undefined;
  }
  if (!touring.value || tourPaused.value || storyBeats.value.length <= 1) return;
  tourTimer = setInterval(() => {
    if (!touring.value || tourPaused.value || !storyBeats.value.length) return;
    applyTourBeat((tourIndex.value + 1) % storyBeats.value.length);
  }, 2800);
}

function applyTourBeat(idx: number) {
  const beats = storyBeats.value;
  if (!beats.length) return;
  const normalized = ((idx % beats.length) + beats.length) % beats.length;
  const beat = beats[normalized];
  tourIndex.value = normalized;
  tourBeatSeq.value++;
  activeStoryId.value = beat.storyId ?? null;
  highlightChartIndex(beat.xIndex);
}

function startTour(startAt = 0) {
  if (!storyBeats.value.length) return;
  touring.value = true;
  tourPaused.value = false;
  applyTourBeat(startAt);
  scheduleTourTick();
}

function stepTour(delta: number) {
  if (!storyBeats.value.length) return;
  applyTourBeat(tourIndex.value + delta);
  scheduleTourTick();
}

function togglePauseTour() {
  if (!touring.value) return;
  tourPaused.value = !tourPaused.value;
  scheduleTourTick();
}

function resolveFocusBeat(target?: ExplorerFocusTarget, focusKey?: string | null): { xIndex?: number; storyId?: string } {
  if (focusKey) {
    const xIdx = (queryData.value?.xKeys ?? []).indexOf(focusKey);
    if (xIdx >= 0) {
      const kpiMatch = analysis.value.kpis.find(k => k.xIndex === xIdx);
      return { xIndex: xIdx, storyId: kpiMatch?.id };
    }
    const scatterSeries = (queryData.value?.echartsOption?.series as Array<{ type?: string; data?: Array<{ xValue?: string; name?: string }> }> | undefined)?.[0];
    if (scatterSeries?.type === 'scatter' && Array.isArray(scatterSeries.data)) {
      const sIdx = scatterSeries.data.findIndex(pt => pt?.xValue === focusKey || pt?.name === focusKey);
      if (sIdx >= 0) {
        const kpiMatch = analysis.value.kpis.find(k => k.xIndex === sIdx);
        return { xIndex: sIdx, storyId: kpiMatch?.id };
      }
    }
  }
  if (!target || target === 'none') return {};
  if (target === 'others') {
    const idx = (queryData.value?.xKeys ?? []).indexOf(OTHERS_KEY);
    return idx >= 0 ? { xIndex: idx } : {};
  }
  const kpi = analysis.value.kpis.find(k => k.id === target);
  if (kpi?.xIndex != null) return { xIndex: kpi.xIndex, storyId: kpi.id };
  const finding = analysis.value.findings.find(f => f.kind === target);
  return { xIndex: finding?.xIndex, storyId: finding?.id };
}

function replaySpotlight(target?: ExplorerFocusTarget, focusKey?: string | null) {
  const beat = resolveFocusBeat(target, focusKey);
  if (beat.xIndex == null && !beat.storyId) return;
  activeStoryId.value = beat.storyId ?? null;
  highlightChartIndex(beat.xIndex);
}

function scheduleAiSpotlight(target?: ExplorerFocusTarget, focusKey?: string | null, immediate = false) {
  clearTimeout(spotlightTimer);
  if ((!target || target === 'none') && !focusKey) return;
  const delay = prefersReducedMotion() || immediate ? 120 : 820;
  spotlightTimer = setTimeout(() => { replaySpotlight(target, focusKey); }, delay);
}

function toggleTour() {
  if (touring.value) {
    stopTour();
    highlightChartIndex();
    return;
  }
  startTour(0);
}

async function copyExecutiveBrief() {
  const text = formatExecutiveBrief(analysis.value, spec.value ? catalog.value?.datasets.find(d => d.id === spec.value?.dataset)?.label : undefined);
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    clearTimeout(copiedBriefTimer);
    copiedBrief.value = true;
    copiedBriefTimer = setTimeout(() => { copiedBrief.value = false; }, 2200);
  } catch {
    // Ignore clipboard unavailability
  }
}

function exportPng() {
  shareMenuOpen.value = false;
  if (!activeChart || activeChart.isDisposed?.()) return;
  const url = activeChart.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: '#ffffff' });
  const name = `${spec.value?.dataset ?? 'chart'}_${Date.now()}.png`;
  triggerDownload(name, url);
}

function exportCsv() {
  shareMenuOpen.value = false;
  if (!derivedTable.value.rows.length) return;
  const csv = buildExplorerCsv(derivedTable.value);
  const name = `${spec.value?.dataset ?? 'chart'}_${Date.now()}.csv`;
  triggerDownload(name, new Blob([csv], { type: 'text/csv;charset=utf-8' }));
}

async function copyShareLink() {
  shareMenuOpen.value = false;
  if (spec.value) writeSpecToLocation(spec.value);
  try {
    await navigator.clipboard.writeText(window.location.href);
    clearTimeout(copiedTimer);
    copiedLink.value = true;
    copiedTimer = setTimeout(() => { copiedLink.value = false; }, 2200);
  } catch {
    // Fallback silent ignore when clipboard API unavailable
  }
}

const canKeepOnlyPoint = computed(() => {
  const pa = pointAction.value;
  const dim = spec.value?.x.dimension;
  if (!pa || pa.xValue === OTHERS_KEY) return false;
  return dim === 'product' || dim === 'process' || dim === 'unit';
});

const canExcludePoint = computed(() => {
  const pa = pointAction.value;
  const dim = spec.value?.x.dimension;
  if (!pa || pa.xValue === OTHERS_KEY) return false;
  return dim === 'product' || dim === 'process';
});

function keepOnlyPoint() {
  const pa = pointAction.value;
  const current = spec.value;
  if (!pa || !current) return;
  const dim = current.x.dimension;
  pointAction.value = null;
  if (dim === 'product') {
    void change({ filters: { productTypeIds: [pa.xValue], excludeProductTypeIds: (current.filters.excludeProductTypeIds ?? []).filter(id => id !== pa.xValue) } });
  } else if (dim === 'process') {
    void change({ filters: { processNames: [pa.xValue], excludeProcessNames: (current.filters.excludeProcessNames ?? []).filter(n => n !== pa.xValue) } });
  } else if (dim === 'unit') {
    void change({ filters: { unit: pa.xValue } });
  }
}

function excludePoint() {
  const pa = pointAction.value;
  const current = spec.value;
  if (!pa || !current) return;
  const dim = current.x.dimension;
  pointAction.value = null;
  if (dim === 'product') {
    const next = Array.from(new Set([...(current.filters.excludeProductTypeIds ?? []), pa.xValue]));
    void change({ filters: { excludeProductTypeIds: next, productTypeIds: (current.filters.productTypeIds ?? []).filter(id => id !== pa.xValue) } });
  } else if (dim === 'process') {
    const next = Array.from(new Set([...(current.filters.excludeProcessNames ?? []), pa.xValue]));
    void change({ filters: { excludeProcessNames: next, processNames: (current.filters.processNames ?? []).filter(n => n !== pa.xValue) } });
  }
}

function drillPendingPoint() {
  const pa = pointAction.value;
  if (!pa) return;
  pointAction.value = null;
  void drill(pa.params);
}

async function edit(presetPrompt?: string) {
  const current = spec.value;
  const text = (presetPrompt ?? instruction.value).trim();
  if (!current || editing.value || loading.value || !text) return;
  clearEditTimers();
  if (aiLayout.value === 'hidden') setAiLayout(lastOpenLayout.value);
  railTab.value = 'chat';
  const recentHistory = chatTurns.value.slice(-6).map(turn => ({ role: turn.role, text: turn.text }));
  instruction.value = '';
  chatTurns.value = [...chatTurns.value, { id: ++turnSeq, role: 'user' as const, text, displayedText: text }].slice(-20);
  scrollChatToBottom();

  editing.value = true;
  draftStage.value = 1;
  draftStageTimer = setInterval(() => {
    draftStage.value = draftStage.value >= 3 ? 3 : draftStage.value + 1;
  }, 900);

  let activeRev = revision;
  try {
    const data = unwrap(await aiEditFactoryExplorer({
      factoryId: props.factoryId,
      currentSpec: current,
      instruction: text,
      locale: locale.value || undefined,
      history: recentHistory,
      viewOptions: currentViewOptions(),
    }));
    if (activeRev !== revision) return;
    if (data.unsupportedReason) {
      appendAssistantTurn(data.unsupportedReason, { unsupported: true });
      return;
    }

    const hasSpecPatch = Boolean(data.patch && Object.keys(data.patch).length);
    const hasViewPatch = Boolean(data.viewPatch && Object.keys(data.viewPatch).length);

    if (data.mode === 'answer' && !hasSpecPatch && !hasViewPatch) {
      const focusTarget: ExplorerFocusTarget = data.focus ?? 'none';
      const focusKey = data.focusKey ?? null;
      appendAssistantTurn(data.summary || t('answerBadge'), {
        mode: 'answer',
        focusTarget: focusTarget !== 'none' ? focusTarget : undefined,
        focusKey,
      });
      if (focusTarget !== 'none' || focusKey) scheduleAiSpotlight(focusTarget, focusKey, true);
      return;
    }

    const prevSnapshot: FactoryChartSpec = JSON.parse(JSON.stringify(current));
    const viewDiffs = applyViewOptions(data.viewPatch);
    const appliedView = hasViewPatch ? currentViewOptions() : undefined;
    let changed: ExplorerControl[] = [];
    let specDiffs: ExplorerDiffPill[] = [];
    let appliedSnapshot: FactoryChartSpec | undefined;

    if (hasSpecPatch) {
      const pending = change(data.patch, data.result);
      activeRev = revision;
      await pending;
      if (activeRev !== revision || !spec.value) return;
      changed = diffChangedControls(prevSnapshot, spec.value);
      specDiffs = catalog.value ? describeSpecDiff(prevSnapshot, spec.value, catalog.value, locale.value) : [];
      if (prevSnapshot.dataset !== spec.value.dataset) {
        const dsLabel = catalog.value?.datasets.find(d => d.id === spec.value?.dataset)?.label ?? spec.value.dataset;
        specDiffs.unshift({ key: 'dataset', label: dsLabel });
      }
      if (changed.length) appliedSnapshot = JSON.parse(JSON.stringify(spec.value));
    }

    const diffs = [...specDiffs, ...viewDiffs];
    if (diffs.length) {
      clearTimeout(diffTimer);
      lastDiffs.value = diffs;
      diffTimer = setTimeout(() => { lastDiffs.value = []; }, 6500);
    }
    const anyChange = changed.length > 0 || viewDiffs.length > 0;
    const focusTarget: ExplorerFocusTarget = anyChange ? (data.focus ?? 'peak') : 'none';
    const focusKey = data.focusKey ?? null;
    appendAssistantTurn(data.summary || t('changed'), {
      mode: 'edit',
      unsupported: !anyChange,
      diffs,
      snapshotSpec: appliedSnapshot,
      snapshotView: viewDiffs.length ? appliedView : undefined,
      focusTarget: focusTarget !== 'none' ? focusTarget : undefined,
      focusKey,
    });
    if (anyChange && (focusTarget !== 'none' || focusKey)) {
      scheduleAiSpotlight(focusTarget, focusKey, !hasSpecPatch);
    }
    if (changed.length) {
      highlightedControls.value = changed;
      pulseTimer = setTimeout(() => { highlightedControls.value = []; }, 2200);
    }
  } catch (error) {
    if (activeRev === revision) appendAssistantTurn(errorMessage(error), { unsupported: true });
  } finally {
    if (activeRev === revision) {
      stopDraftStages();
      editing.value = false;
    }
  }
}

function highlightChartIndex(xIndex?: number) {
  if (!activeChart || activeChart.isDisposed?.()) return;
  if (lastHighlightedIdx !== null) {
    activeChart.dispatchAction({ type: 'downplay', seriesIndex: 0, dataIndex: lastHighlightedIdx });
    lastHighlightedIdx = null;
  }
  if (xIndex == null || xIndex < 0) return;
  lastHighlightedIdx = xIndex;
  activeChart.dispatchAction({ type: 'highlight', seriesIndex: 0, dataIndex: xIndex });
  activeChart.dispatchAction({ type: 'showTip', seriesIndex: 0, dataIndex: xIndex });
}

function onInsightClick(item: { xKey?: string; xLabel?: string }) {
  if (!item.xKey) return;
  void drill({ xValue: item.xKey, name: item.xLabel ?? item.xKey });
}

function onTableRowClick(row: Record<string, unknown>) {
  if (typeof row._xValue !== 'string') return;
  void drill({
    xValue: row._xValue,
    seriesValue: typeof row._seriesValue === 'string' ? row._seriesValue : undefined,
    name: String(row.label ?? row.x ?? row.name ?? row._xValue),
    seriesName: typeof row.series === 'string' ? row.series : undefined,
  });
}

async function drill(params: {
  xValue?: string;
  seriesValue?: string;
  dataIndex?: number;
  seriesIndex?: number;
  name?: string;
  seriesName?: string;
  data?: unknown;
}) {
  const data = queryData.value;
  const current = data?.resolvedSpec ?? spec.value;
  if (data?.status !== 'ok' || !current) return;
  const xKeys = data.xKeys ?? [];
  const seriesKeys = data.seriesKeys ?? [];
  let xValue = params.dataIndex != null ? xKeys[params.dataIndex] : undefined;
  let seriesValue: string | null | undefined;
  const chart = current.chartType;
  if (params.xValue != null) {
    xValue = params.xValue;
    seriesValue = params.seriesValue;
  } else if (chart === 'heatmap' && Array.isArray(params.data)) {
    const [xi, si] = params.data as [number, number];
    xValue = xKeys[xi];
    seriesValue = seriesKeys[si] ?? undefined;
  } else if (chart === 'scatter' && params.data && typeof params.data === 'object') {
    const point = params.data as { xValue?: string; seriesValue?: string | null };
    xValue = point.xValue ?? xValue;
    seriesValue = point.seriesValue ?? undefined;
  } else if (current.seriesBy !== 'none') {
    const series = (data.echartsOption?.series as Array<{ seriesValue?: string | null }> | undefined) ?? [];
    const rawSeries = params.seriesIndex != null ? series[params.seriesIndex]?.seriesValue : undefined;
    seriesValue = rawSeries ?? undefined;
  }
  xValue = xValue ?? params.name ?? '';
  if (!xValue) return;
  const id = ++detailRevision;
  bucket.value = [params.name || xValue, params.seriesName || seriesValue].filter(Boolean).join(' · ');
  detail.value = undefined;
  detailError.value = '';
  drawer.value = true;
  try {
    const rows = unwrap(await drilldownFactoryExplorer({
      factoryId: props.factoryId, spec: current, xValue, seriesValue,
    }));
    if (id === detailRevision) detail.value = rows;
  } catch (error) {
    if (id === detailRevision) detailError.value = errorMessage(error);
  }
}

watch([chartEl, queryData, showMeanLine, enableZoom, showDataLabels, horizontalBars, percentStack, showPareto, targetLine, targetLabel, locale], ([el, data, meanLine, zoom, dataLabels, horizontal, pctStack, pareto, tLine, tLabel, loc], _, cleanup) => {
  if (!el || data?.status !== 'ok' || !data.echartsOption) {
    activeChart = null;
    return;
  }
  const chart = echarts.init(el, 'cretas');
  activeChart = chart;
  const current = data.resolvedSpec ?? spec.value!;
  const option = data.echartsOption;
  let narrow = el.clientWidth <= 720;
  const reduced = prefersReducedMotion();
  const extras = {
    showMeanLine: meanLine,
    enableZoom: zoom,
    showDataLabels: dataLabels,
    horizontal,
    xKeys: data.xKeys,
    percentStack: pctStack,
    showPareto: pareto,
    paretoLabel: t('paretoCurve'),
    locale: loc,
    targetLine: tLine,
    targetLabel: tLabel,
  };
  chart.setOption(enhanceExplorerOption(option, current, narrow, reduced, extras), true);
  chart.on('click', (params: Record<string, unknown>) => {
    stopTour();
    const xKeys = data.xKeys ?? [];
    const seriesKeys = data.seriesKeys ?? [];
    const dataIndex = typeof params.dataIndex === 'number' ? params.dataIndex : undefined;
    const seriesIndex = typeof params.seriesIndex === 'number' ? params.seriesIndex : undefined;
    const pSeries = seriesIndex != null ? (data.echartsOption?.series as Array<{ isComparison?: boolean; seriesValue?: string | null }> | undefined)?.[seriesIndex] : undefined;
    if (pSeries?.isComparison) return;
    let xValue = dataIndex != null ? xKeys[dataIndex] : undefined;
    let seriesValue: string | undefined;
    if (current.chartType === 'heatmap' && Array.isArray(params.data)) {
      const [xi, si] = params.data as [number, number];
      xValue = xKeys[xi];
      seriesValue = seriesKeys[si] ?? undefined;
    } else if (current.chartType === 'scatter' && params.data && typeof params.data === 'object') {
      const pt = params.data as { xValue?: string; seriesValue?: string | null };
      xValue = pt.xValue ?? xValue;
      seriesValue = pt.seriesValue ?? undefined;
    } else if (current.seriesBy !== 'none') {
      seriesValue = pSeries?.seriesValue ?? undefined;
    }
    xValue = xValue ?? (typeof params.name === 'string' ? params.name : '');
    if (!xValue) return;
    const evt = params.event as { offsetX?: number; offsetY?: number } | undefined;
    const cardW = chartCardEl.value?.clientWidth ?? el.clientWidth;
    const cardH = chartCardEl.value?.clientHeight ?? el.clientHeight;
    const rawX = (evt?.offsetX ?? el.clientWidth / 2) + 16;
    const rawY = (evt?.offsetY ?? 120) + 16;
    pointAction.value = {
      x: Math.max(12, Math.min(rawX, cardW - 220)),
      y: Math.max(12, Math.min(rawY, cardH - 132)),
      title: [typeof params.name === 'string' ? params.name : xValue, typeof params.seriesName === 'string' ? params.seriesName : ''].filter(Boolean).join(' · '),
      xValue,
      seriesValue,
      seriesName: typeof params.seriesName === 'string' ? params.seriesName : undefined,
      params: params as Parameters<typeof drill>[0],
    };
  });
  const observer = new ResizeObserver(() => {
    const next = el.clientWidth <= 720;
    if (narrow !== next) {
      narrow = next;
      chart.setOption(enhanceExplorerOption(option, current, narrow, reduced, extras), true);
    }
    chart.resize();
  });
  observer.observe(el);
  cleanup(() => {
    observer.disconnect();
    if (activeChart === chart) activeChart = null;
    lastHighlightedIdx = null;
    chart.dispose();
  });
}, { flush: 'post' });

function exitOnEscape(event: KeyboardEvent) {
  if (event.key === 'Escape' && !event.defaultPrevented) {
    if (pointAction.value) { pointAction.value = null; return; }
    if (shareMenuOpen.value) { shareMenuOpen.value = false; return; }
    if (savePopoverOpen.value) { savePopoverOpen.value = false; return; }
    if (touring.value) { stopTour(); highlightChartIndex(); return; }
    if (!drawer.value) isFullscreen.value = false;
  }
}

watch(isFullscreen, (open, _, cleanup) => {
  if (!open) return;
  window.addEventListener('keydown', exitOnEscape);
  cleanup(() => window.removeEventListener('keydown', exitOnEscape));
});

onBeforeUnmount(() => {
  revision++;
  detailRevision++;
  stopTour();
  cleanupDragListeners?.();
  clearTimeout(spotlightTimer);
  clearTimeout(pulseTimer);
  clearTimeout(diffTimer);
  clearTimeout(copiedTimer);
  clearTimeout(copiedBriefTimer);
  clearTimeout(showMeTimer);
  stopHeadlineTyping();
  stopDraftStages();
  if (kpiRaf) cancelAnimationFrame(kpiRaf);
  activeTypers.forEach(clearInterval);
  activeTypers.clear();
});

const draftStageLabel = computed(() =>
  draftStage.value === 1 ? t('stageParse')
    : draftStage.value === 2 ? t('stageValidate')
      : t('stageRender'));
</script>

<template>
  <Teleport to="body" :disabled="!isFullscreen">
    <section class="studio fce-studio" :class="{ 'studio--fullscreen': isFullscreen }" :aria-busy="loading">
      <div v-if="failure" class="row">
        <CompatAlert type="error" :closable="false" :title="failure" />
        <CompatButton @click="spec ? runQuery(spec) : loadCatalog(retryDataset)">{{ t('retry') }}</CompatButton>
        <CompatButton v-if="!catalog && history.length" @click="undo">↶ {{ t('undo') }}</CompatButton>
      </div>

      <div v-if="!catalog && loading" class="chart-skeleton" role="status" :aria-label="t('loading')">
        <span class="sr-only">{{ t('loading') }}</span>
        <div class="skeleton-bars" aria-hidden="true">
          <span v-for="n in 5" :key="n" class="skeleton-bar" :style="{ '--bar-idx': n }" />
        </div>
      </div>

      <template v-if="catalog && spec">
        <!-- ── Unified Studio Header ─────────────────────────────────── -->
        <header class="studio-header build-step" style="--build-delay: 0ms">
          <div class="header-left">
            <div v-if="catalog.datasets.length > 1" class="segmented" :class="{ pulse: highlightedControls.includes('dataset') }">
              <button
                v-for="d in catalog.datasets" :key="d.id" type="button"
                class="seg-btn" :class="{ 'seg-btn--active': spec.dataset === d.id }"
                :aria-pressed="spec.dataset === d.id" @click="switchDataset(d.id)"
              >{{ d.label }}</button>
            </div>
            <span v-if="catalog.datasets.length > 1 && catalog.presets.length" class="header-divider" aria-hidden="true" />
            <div v-if="catalog.presets.length || savedViews.length" class="preset-strip">
              <button
                v-for="p in catalog.presets" :key="p.id" type="button"
                class="preset-pill" :class="{ 'preset-pill--active': matchesPresetSpec(spec, p.spec) }"
                :aria-pressed="matchesPresetSpec(spec, p.spec)" @click="replaceSpec(p.spec)"
              >{{ p.label }}</button>
              <span v-for="sv in savedViews" :key="sv.id" class="saved-pill" :title="sv.shared ? t('sharedBadge') : undefined">
                <button type="button" class="saved-pill-main" @click="applySavedView(sv)">
                  <span aria-hidden="true">★</span> {{ sv.name }}
                </button>
                <button type="button" class="saved-pill-del" :aria-label="t('removeView')" @click.stop="removeSavedView(sv.id)">×</button>
              </span>
            </div>
          </div>
          <div class="header-actions">
            <div v-if="aiLayout !== 'hidden'" class="layout-switcher" role="group" :aria-label="t('aiCopilot')">
              <button
                type="button" class="layout-btn" :class="{ 'layout-btn--active': aiLayout === 'right' }"
                :aria-pressed="aiLayout === 'right'" :title="t('layoutRight')"
                @click="setAiLayout('right')"
              ><span aria-hidden="true">◧</span> {{ t('layoutRight') }}</button>
              <button
                type="button" class="layout-btn" :class="{ 'layout-btn--active': aiLayout === 'bottom' }"
                :aria-pressed="aiLayout === 'bottom'" :title="t('layoutBottom')"
                @click="setAiLayout('bottom')"
              ><span aria-hidden="true">⬓</span> {{ t('layoutBottom') }}</button>
              <button
                type="button" class="layout-btn" :class="{ 'layout-btn--active': aiLayout === 'canvas' }"
                :aria-pressed="aiLayout === 'canvas'" :title="t('layoutCanvas')"
                @click="setAiLayout('canvas')"
              ><span aria-hidden="true">✦</span> {{ t('layoutCanvas') }}</button>
              <button
                type="button" class="layout-btn layout-btn--icon" :title="t('layoutHide')" :aria-label="t('layoutHide')"
                @click="setAiLayout('hidden')"
              >×</button>
            </div>
            <CompatButton v-else size="small" type="primary" plain @click="setAiLayout(lastOpenLayout)">
              ✦ {{ t('openAi') }}
            </CompatButton>
            <div class="save-view-wrap">
              <CompatButton size="small" :type="savePopoverOpen ? 'primary' : 'default'" :plain="savePopoverOpen"
                @click="savePopoverOpen = !savePopoverOpen">★ {{ t('saveView') }}</CompatButton>
              <div v-if="savePopoverOpen" class="save-popover">
                <CompatInput v-model="saveViewName" size="small" :placeholder="t('saveViewPlaceholder')" @keyup.enter="commitSaveView" />
                <CompatButton size="small" type="primary" :disabled="!saveViewName.trim()" @click="commitSaveView">{{ t('save') }}</CompatButton>
              </div>
            </div>
            <div class="save-view-wrap">
              <CompatButton size="small" :type="shareMenuOpen || copiedLink ? 'primary' : 'default'"
                :plain="shareMenuOpen || copiedLink" :aria-expanded="shareMenuOpen"
                @click="shareMenuOpen = !shareMenuOpen; savePopoverOpen = false">
                {{ copiedLink ? t('copied') : `${t('shareExport')} ▾` }}
              </CompatButton>
              <div v-if="shareMenuOpen" class="share-menu" role="menu">
                <button v-if="queryData?.status === 'ok'" type="button" class="pop-btn" @click="exportPng">{{ t('exportPngFull') }}</button>
                <button v-if="derivedTable.rows.length" type="button" class="pop-btn" @click="exportCsv">{{ t('exportCsvFull') }}</button>
                <button type="button" class="pop-btn" @click="copyShareLink">{{ t('copyLinkFull') }}</button>
              </div>
            </div>
            <CompatButton v-if="derivedTable.rows.length" size="small" :aria-expanded="showTable"
              @click="showTable = !showTable">
              {{ t(showTable ? 'hideTable' : 'showTable') }}
            </CompatButton>
            <CompatButton size="small" :aria-pressed="isFullscreen" @click="isFullscreen = !isFullscreen">
              {{ t(isFullscreen ? 'exitFullscreen' : 'fullscreen') }}
            </CompatButton>
            <CompatButton size="small" :disabled="!history.length" @click="undo">↶ {{ t('undo') }}</CompatButton>
            <CompatButton size="small" @click="replaceSpec(sanitizeSpecForCatalog(catalog.defaultSpec, catalog))">{{ t('reset') }}</CompatButton>
          </div>
        </header>

        <!-- ── Adaptive Multi-Layout Workspace ───────────────────────── -->
        <div
          class="studio-grid"
          :class="[`studio-grid--${aiLayout}`, { 'studio-grid--dragging': Boolean(draggingResize) }]"
          :style="{ '--rail-width': rightWidth + 'px', '--bottom-height': bottomHeight + 'px' }"
        >
          <!-- Left / Top: Chart Workspace -->
          <div class="workspace-col">
            <!-- Compact Axis Ribbon + Chart-Type Pills -->
            <div class="ribbon build-step" style="--build-delay: 55ms">
              <div v-if="aiLayout !== 'canvas' || canvasControlsOpen" class="ribbon-fields">
                <label class="field-dim" :class="{ pulse: highlightedControls.includes('x') }">{{ t('x') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="spec.x.dimension"
                    @update:model-value="change({ x: { dimension: $event }, ...($event === 'date' ? { includeOthers: false } : { compareMode: 'none' }) })">
                    <CompatOption v-for="o in catalog.dimensions" :key="o.id" :label="o.label" :value="o.id" />
                  </CompatSelect>
                </label>
                <label v-if="spec.x.dimension === 'date'" class="field-compact" :class="{ pulse: highlightedControls.includes('timeGrain') }">{{ t('timeGrain') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="spec.x.timeGrain" @update:model-value="change({ x: { timeGrain: $event } })">
                    <CompatOption v-for="o in catalog.timeGrains" :key="o.id" :label="o.label" :value="o.id" />
                  </CompatSelect>
                </label>
                <label class="field-metric" :class="{ pulse: highlightedControls.includes('y') }">{{ t('y') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="metricIds" multiple collapse-tags collapse-tags-tooltip @update:model-value="changeMetrics">
                    <CompatOption v-for="o in catalog.metrics" :key="o.id" :label="o.label" :value="o.id"
                      :disabled="metricIds.includes(o.id) ? metricIds.length === 1 : metricIds.length >= 3" />
                  </CompatSelect>
                </label>
                <label class="field-dim" :class="{ pulse: highlightedControls.includes('seriesBy') }">{{ t('seriesBy') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="spec.seriesBy" @update:model-value="change({ seriesBy: $event })">
                    <CompatOption v-for="o in catalog.seriesBy" :key="o.id" :label="o.label" :value="o.id" />
                  </CompatSelect>
                </label>
                <button v-if="canSwapDimensions" type="button" class="swap-btn" :title="t('swapDims')" :aria-label="t('swapDims')" @click="swapDimensions">⇄</button>
                <label class="field-std" :class="{ pulse: highlightedControls.includes('unit') }">{{ t('unit') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="spec.filters.unit" clearable :placeholder="t('all')"
                    @update:model-value="change({ filters: { unit: $event ?? null } })">
                    <CompatOption v-for="o in catalog.units" :key="o.unit" :label="(o.unit || t('unknownUnit')) + ' (' + o.rowCount + ')'" :value="o.unit" />
                  </CompatSelect>
                </label>
                <label class="field-std" :class="{ pulse: highlightedControls.includes('sort') }">{{ t('sort') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="(spec.sort.by === 'x' ? 'x' : 'metric') + '-' + spec.sort.order"
                    @update:model-value="change({ sort: { by: $event.startsWith('x-') ? 'x' : 'y', order: $event.endsWith('asc') ? 'asc' : 'desc' } })">
                    <CompatOption v-for="key in ['x-asc', 'x-desc', 'metric-desc', 'metric-asc']" :key="key" :value="key" :label="t(key)" />
                  </CompatSelect>
                </label>
                <label class="field-compact" :class="{ pulse: highlightedControls.includes('topN') }">{{ t('topN') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="spec.topN ?? 0" @update:model-value="changeTopN">
                    <CompatOption v-for="n in [5, 8, 10, 15, 20, 0]" :key="n" :value="n" :label="n ? String(n) : t('all')" />
                  </CompatSelect>
                </label>
                <button v-if="canShowOthers" type="button" class="ribbon-toggle"
                  :class="{ 'ribbon-toggle--active': spec.includeOthers, pulse: highlightedControls.includes('includeOthers') }"
                  :aria-pressed="Boolean(spec.includeOthers)"
                  @click="change({ includeOthers: !spec.includeOthers })">{{ t('includeOthers') }}</button>
                <label v-if="canShowCompare" class="field-std" :class="{ pulse: highlightedControls.includes('compareMode') }">{{ t('compare') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="spec.compareMode ?? 'none'" @update:model-value="change({ compareMode: $event })">
                    <CompatOption value="none" :label="t('compareNone')" />
                    <CompatOption value="previous_period" :label="t('comparePrev')" />
                    <CompatOption value="yoy" :label="t('compareYoy')" />
                  </CompatSelect>
                </label>
              </div>
              <div class="active-chips-bar">
                <div class="date-quick-pills" role="group">
                  <button type="button" class="date-pill" @click="applyDatePreset('7d')">{{ t('date7d') }}</button>
                  <button type="button" class="date-pill" @click="applyDatePreset('30d')">{{ t('date30d') }}</button>
                  <button type="button" class="date-pill" @click="applyDatePreset('thisMonth')">{{ t('dateThisMonth') }}</button>
                  <button type="button" class="date-pill" @click="applyDatePreset('lastMonth')">{{ t('dateLastMonth') }}</button>
                </div>
                <span v-for="chip in activeFilterChips" :key="chip.key" class="filter-chip"
                  :class="{ 'filter-chip--exclude': chip.exclude }">
                  <span>{{ chip.label }}</span>
                  <button type="button" class="filter-chip-x" :aria-label="chip.label" @click="chip.onRemove()">×</button>
                </span>
                <button v-if="activeFilterChips.length >= 2" type="button" class="clear-chips-btn" @click="clearAllFilters">{{ t('clearFilters') }}</button>
              </div>
              <div class="ribbon-bar">
                <div class="chart-type-strip" :class="{ pulse: highlightedControls.includes('chartType') }" :aria-label="t('chartType')">
                  <button
                    v-for="o in catalog.chartTypes" :key="o.id" type="button"
                    class="type-pill" :class="{ 'type-pill--active': spec.chartType === o.id }"
                    :aria-pressed="spec.chartType === o.id" @click="applyChartType(o.id)"
                  >
                    <span class="type-glyph" aria-hidden="true">{{ CHART_GLYPHS[o.id] || '●' }}</span>{{ o.label }}
                  </button>
                </div>
                <div class="ribbon-bar-right">
                  <span v-if="showMeNotice" class="showme-pill" role="status">{{ showMeNotice }}</span>
                  <Transition name="explorer-reveal">
                    <div v-if="lastDiffs.length" class="diff-inline" role="status">
                      <span class="diff-label">{{ t('changed') }}</span>
                      <span v-for="pill in lastDiffs" :key="pill.key" class="diff-chip diff-chip--sm">{{ pill.label }}</span>
                      <button type="button" class="diff-undo" @click="undo">↶ {{ t('undo') }}</button>
                    </div>
                  </Transition>
                  <button v-if="canShowHorizontal" type="button" class="mini-toggle"
                    :class="{ 'mini-toggle--active': horizontalBars }" :aria-pressed="horizontalBars"
                    @click="horizontalBars = !horizontalBars">{{ t('horizontal') }}</button>
                  <button v-if="canShowPercentStack" type="button" class="mini-toggle"
                    :class="{ 'mini-toggle--active': percentStack }" :aria-pressed="percentStack"
                    @click="percentStack = !percentStack">{{ t('percentStack') }}</button>
                  <button v-if="canShowPareto" type="button" class="mini-toggle"
                    :class="{ 'mini-toggle--active': showPareto }" :aria-pressed="showPareto"
                    @click="showPareto = !showPareto">{{ t('pareto') }}</button>
                  <button v-if="canShowLabels" type="button" class="mini-toggle"
                    :class="{ 'mini-toggle--active': showDataLabels }" :aria-pressed="showDataLabels"
                    @click="showDataLabels = !showDataLabels">{{ t('dataLabels') }}</button>
                  <button v-if="canShowMeanLine" type="button" class="mini-toggle"
                    :class="{ 'mini-toggle--active': showMeanLine }" :aria-pressed="showMeanLine"
                    @click="showMeanLine = !showMeanLine">{{ t('meanLine') }}</button>
                  <button v-if="canShowZoom" type="button" class="mini-toggle"
                    :class="{ 'mini-toggle--active': enableZoom }" :aria-pressed="enableZoom"
                    @click="enableZoom = !enableZoom">{{ t('zoom') }}</button>
                  <button v-if="aiLayout === 'canvas'" type="button" class="mini-toggle"
                    :class="{ 'mini-toggle--active': canvasControlsOpen }" :aria-expanded="canvasControlsOpen"
                    @click="canvasControlsOpen = !canvasControlsOpen">
                    {{ canvasControlsOpen ? t('hideChartControls') : t('chartControls') }} ▾
                  </button>
                  <CompatButton size="small" :type="showFilters || activeFilterCount ? 'primary' : 'default'"
                    :plain="showFilters || activeFilterCount > 0" :aria-expanded="showFilters"
                    @click="showFilters = !showFilters">
                    {{ t('filters') }}<template v-if="activeFilterCount"> ({{ activeFilterCount }})</template>
                  </CompatButton>
                </div>
              </div>
            </div>

            <!-- Collapsible Secondary Filter Strip -->
            <Transition name="explorer-reveal">
              <div v-if="showFilters" class="filter-drawer">
                <label v-if="catalog.products.length" :class="{ pulse: highlightedControls.includes('productTypeIds') }">{{ t('products') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="spec.filters.productTypeIds ?? []" multiple filterable collapse-tags clearable
                    :placeholder="t('all')" @update:model-value="change({ filters: { productTypeIds: $event } })">
                    <CompatOption v-for="o in catalog.products" :key="o.code" :label="o.name" :value="o.code" />
                  </CompatSelect>
                </label>
                <label v-if="catalog.processes.length" :class="{ pulse: highlightedControls.includes('processNames') }">{{ t('processes') }}
                  <CompatSelect :teleported="!isFullscreen" :model-value="spec.filters.processNames ?? []" multiple filterable collapse-tags clearable
                    :placeholder="t('all')" @update:model-value="change({ filters: { processNames: $event } })">
                    <CompatOption v-for="name in catalog.processes" :key="name" :label="name" :value="name" />
                  </CompatSelect>
                </label>
                <label v-if="kind === 'cost'" class="costed" :class="{ pulse: highlightedControls.includes('onlyCosted') }">
                  <input type="checkbox" :checked="spec.filters.onlyCosted" @change="change({ filters: { onlyCosted: !spec.filters.onlyCosted } })">
                  {{ t('onlyCosted') }}
                </label>
              </div>
            </Transition>

            <!-- Chart Stage -->
            <div ref="chartCardEl" class="chart-card build-step" style="--build-delay: 115ms" @click.self="pointAction = null">
              <div v-if="pointAction" class="point-popover" :style="{ left: pointAction.x + 'px', top: pointAction.y + 'px' }" role="menu">
                <div class="point-popover-head">
                  <span class="point-popover-title">{{ pointAction.title }}</span>
                  <button type="button" class="point-popover-close" @click="pointAction = null">×</button>
                </div>
                <div class="point-popover-actions">
                  <button type="button" class="pop-btn pop-btn--explain" @click="explainPendingPoint">✦ {{ t('explainPoint') }}</button>
                  <button type="button" class="pop-btn pop-btn--primary" @click="drillPendingPoint">{{ t('viewDetails') }}</button>
                  <button v-if="canKeepOnlyPoint" type="button" class="pop-btn" @click="keepOnlyPoint">{{ t('keepOnly') }}</button>
                  <button v-if="canExcludePoint" type="button" class="pop-btn pop-btn--danger" @click="excludePoint">{{ t('excludeItem') }}</button>
                </div>
              </div>
              <div v-if="editing" class="draft-overlay" role="status">
                <div class="draft-progress" aria-hidden="true" />
                <div class="draft-pill">
                  <span class="draft-dot" aria-hidden="true" />
                  <span>{{ draftStageLabel }}</span>
                </div>
              </div>
              <div v-if="loading" class="chart-skeleton" role="status" :aria-label="t('loading')">
                <span class="sr-only">{{ t('loading') }}</span>
                <div class="skeleton-bars" aria-hidden="true">
                  <span v-for="n in 5" :key="n" class="skeleton-bar" :style="{ '--bar-idx': n }" />
                </div>
              </div>
              <template v-else-if="queryData">
                <template v-if="queryData.status === 'ok' && queryData.echartsOption && !isEmptyChartResult">
                  <Transition name="explorer-reveal">
                    <div v-if="activeStoryBeat" class="story-hud" role="status" aria-live="polite">
                      <div class="story-hud-main">
                        <span class="story-hud-spark" aria-hidden="true">✦</span>
                        <span class="story-hud-step">{{ tourIndex + 1 }} / {{ storyBeats.length }}</span>
                        <span class="story-hud-badge">{{ activeStoryBeat.badge }}</span>
                        <span class="story-hud-caption">{{ activeStoryBeat.caption }}</span>
                      </div>
                      <div class="story-hud-controls">
                        <button type="button" class="hud-btn" :title="t('storyPrev')" :aria-label="t('storyPrev')" @click="stepTour(-1)">‹</button>
                        <button type="button" class="hud-btn" :title="tourPaused ? t('storyResume') : t('storyPause')" :aria-label="tourPaused ? t('storyResume') : t('storyPause')" @click="togglePauseTour">{{ tourPaused ? '▶' : '❚❚' }}</button>
                        <button type="button" class="hud-btn" :title="t('storyNext')" :aria-label="t('storyNext')" @click="stepTour(1)">›</button>
                        <button type="button" class="hud-btn" :title="t('storyClose')" :aria-label="t('storyClose')" @click="stopTour(); highlightChartIndex()">×</button>
                      </div>
                      <div class="story-hud-progress" aria-hidden="true">
                        <span :key="tourBeatSeq" class="story-hud-bar" :class="{ 'story-hud-bar--paused': tourPaused }" />
                      </div>
                    </div>
                  </Transition>
                  <div ref="chartEl" class="chart" />
                  <div v-if="aiLayout === 'canvas' && (analysis.kpis.length || analysis.headline)" class="canvas-insight-bar">
                    <div class="canvas-kpi-pills">
                      <button
                        v-for="card in analysis.kpis" :key="card.id" type="button"
                        class="canvas-kpi-pill"
                        :class="[`canvas-kpi-pill--${card.tone}`, { 'story-glow': activeStoryId === card.id }]"
                        @mouseenter="highlightChartIndex(card.xIndex)"
                        @mouseleave="highlightChartIndex()"
                        @click="onInsightClick(card)"
                      >
                        <span class="ck-label">{{ card.label }}</span>
                        <strong class="ck-val">{{ kpiDisplayValues[card.id] ?? card.formattedValue }}</strong>
                      </button>
                    </div>
                    <div class="rail-head-tools">
                      <button v-if="storyBeats.length" type="button"
                        class="rail-tool-btn" :class="{ 'rail-tool-btn--active': touring }" @click="toggleTour">
                        {{ touring ? `■ ${t('stopTour')}` : `▶ ${t('guidedTour')}` }}
                      </button>
                      <button v-if="analysis.kpis.length || analysis.headline" type="button" class="rail-tool-btn" @click="copyExecutiveBrief">
                        {{ copiedBrief ? t('copied') : t('copyBrief') }}
                      </button>
                    </div>
                  </div>
                  <div class="meta-bar">
                    <span>{{ t('buckets', { n: queryData.xKeys?.length ?? 0 }) }}</span>
                    <span>{{ t('drillHint') }}</span>
                    <span v-if="derivedTable.rows.length">{{ t('clickRowHint') }}</span>
                  </div>
                </template>
                <Transition name="explorer-reveal">
                  <div v-if="queryData.status === 'needs_action'" class="needs-action-card">
                    <CompatAlert type="warning" :closable="false" :title="queryData.message" />
                    <div class="row action-chips">
                      <CompatButton v-for="a in queryData.suggestedActions ?? []" :key="a.id" type="primary" plain size="small"
                        @click="change(a.patch)">{{ a.label }}</CompatButton>
                    </div>
                  </div>
                </Transition>
                <CompatAlert v-if="queryData.status === 'forbidden'" type="error" :closable="false" :title="queryData.message" />
                <div v-else-if="isEmptyChartResult" class="actionable-empty">
                  <CompatEmpty :description="queryData.message || t('noChart')" />
                  <div class="empty-actions">
                    <CompatButton size="small" type="primary" plain @click="applyDatePreset('90d')">{{ t('expand90d') }}</CompatButton>
                    <CompatButton size="small" @click="applyDatePreset('all')">{{ t('viewAllDates') }}</CompatButton>
                    <CompatButton v-if="kind === 'cost'" size="small" @click="goCostSetup">{{ t('goCostSetup') }}</CompatButton>
                  </div>
                </div>
                <div v-if="coverage || scopeText(queryData.costScope)" class="footer-note">
                  <span v-if="coverage">{{ coverage }}</span>
                  <span v-if="scopeText(queryData.costScope)">{{ scopeText(queryData.costScope) }}</span>
                  <button v-if="(queryData.coverage?.excludedUncosted ?? 0) > 0" type="button" class="inline-action-link" @click="goCostSetup">
                    {{ t('fixUncosted') }}
                  </button>
                </div>
              </template>
            </div>

            <!-- Derived Data Table -->
            <Transition name="explorer-reveal">
              <div v-if="showTable && derivedTable.rows.length" ref="tableEl" class="table-wrap data-table">
                <CompatTable :data="derivedTable.rows" stripe size="small" @row-click="onTableRowClick">
                  <CompatTableColumn v-for="col in derivedTable.columns" :key="col.key" :prop="col.key" :label="col.label" min-width="120">
                    <template #default="{ row }">{{ formatExplorerCell(row[col.key]) }}</template>
                  </CompatTableColumn>
                </CompatTable>
              </div>
            </Transition>
          </div>

          <!-- Draggable Splitter (Right & Bottom Dock Modes) -->
          <div
            v-if="aiLayout === 'right' || aiLayout === 'bottom'"
            class="resize-handle"
            :class="`resize-handle--${aiLayout}`"
            :title="t('dragResizeHint')"
            role="separator"
            :aria-orientation="aiLayout === 'right' ? 'vertical' : 'horizontal'"
            @pointerdown="startResize(aiLayout, $event)"
            @dblclick="resetResize(aiLayout)"
          ><span class="resize-grip" aria-hidden="true" /></div>

          <!-- Adaptive Smart Analysis & AI Copilot Rail / Dock / Canvas Stream -->
          <aside
            v-show="aiLayout !== 'hidden'"
            class="copilot-rail build-step"
            :class="`copilot-rail--${aiLayout}`"
            style="--build-delay: 165ms"
          >
            <!-- Tabbed Header (Right & Bottom Dock Modes) -->
            <div v-if="aiLayout !== 'canvas'" class="rail-tabs-bar">
              <div class="rail-tabs" role="tablist">
                <button
                  type="button" role="tab" class="rail-tab"
                  :class="{ 'rail-tab--active': railTab === 'analysis' }"
                  :aria-selected="railTab === 'analysis'"
                  @click="railTab = 'analysis'"
                >{{ t('tabAnalysis') }}</button>
                <button
                  type="button" role="tab" class="rail-tab"
                  :class="{ 'rail-tab--active': railTab === 'chat' }"
                  :aria-selected="railTab === 'chat'"
                  @click="railTab = 'chat'"
                >
                  {{ t('tabAssistant') }}
                  <span v-if="chatTurns.length" class="tab-badge">{{ chatTurns.length }}</span>
                </button>
              </div>
              <div class="rail-dock-tools">
                <button v-if="aiLayout !== 'bottom'" type="button" class="dock-icon-btn" :title="t('layoutBottom')" @click="setAiLayout('bottom')">⬓</button>
                <button v-if="aiLayout !== 'right'" type="button" class="dock-icon-btn" :title="t('layoutRight')" @click="setAiLayout('right')">◧</button>
                <button type="button" class="dock-icon-btn" :title="t('layoutCanvas')" @click="setAiLayout('canvas')">✦</button>
                <button type="button" class="dock-icon-btn" :title="t('layoutHide')" @click="setAiLayout('hidden')">×</button>
              </div>
            </div>

            <!-- Persistent 1-Line Headline Strip when Chat Tab Active -->
            <p
              v-if="aiLayout !== 'canvas' && railTab === 'chat' && (displayedHeadline || analysis.headline)"
              class="headline-strip"
              :title="analysis.headline"
            >
              <span class="headline-dot" aria-hidden="true" />
              <span class="headline-strip-text">{{ displayedHeadline || analysis.headline }}</span>
            </p>

            <!-- Panel 1: Smart Visual Analysis -->
            <section
              v-show="aiLayout !== 'canvas' && railTab === 'analysis'"
              class="rail-card analysis-card"
              :aria-label="t('smartAnalysis')"
            >
              <div class="rail-head">
                <h3>{{ t('smartAnalysis') }}</h3>
                <div class="rail-head-tools">
                  <button v-if="storyBeats.length" type="button"
                    class="rail-tool-btn" :class="{ 'rail-tool-btn--active': touring }" @click="toggleTour">
                    {{ touring ? `■ ${t('stopTour')}` : `▶ ${t('guidedTour')}` }}
                  </button>
                  <button v-if="analysis.kpis.length || analysis.headline" type="button" class="rail-tool-btn" @click="copyExecutiveBrief">
                    {{ copiedBrief ? t('copied') : t('copyBrief') }}
                  </button>
                </div>
              </div>
              <p class="headline-text" :class="{ 'typing-cursor': typingHeadline }">
                {{ displayedHeadline || analysis.headline }}
              </p>
              <div v-if="analysis.kpis.length" class="kpi-mini-grid">
                <button
                  v-for="card in analysis.kpis" :key="card.id" type="button"
                  class="kpi-mini"
                  :class="[`kpi-mini--${card.tone}`, { 'kpi-mini--clickable': Boolean(card.xKey), 'story-glow': activeStoryId === card.id }]"
                  @mouseenter="highlightChartIndex(card.xIndex)"
                  @mouseleave="highlightChartIndex()"
                  @click="onInsightClick(card)"
                >
                  <span class="kpi-mini-label">
                    <span class="tone-dot" :class="`tone-dot--${card.tone}`" aria-hidden="true" />
                    {{ card.label }}
                  </span>
                  <strong class="kpi-mini-value">{{ kpiDisplayValues[card.id] ?? card.formattedValue }}</strong>
                  <span class="kpi-mini-sub" :title="card.subLabel">{{ card.subLabel }}</span>
                </button>
              </div>
              <ul v-if="analysis.findings.length" class="finding-list">
                <li
                  v-for="(f, idx) in analysis.findings" :key="f.id"
                  class="finding-item" :class="{ 'finding-item--clickable': Boolean(f.xKey), 'story-glow': activeStoryId === f.id }"
                  :style="{ '--finding-delay': `${idx * 70}ms` }"
                  @mouseenter="highlightChartIndex(f.xIndex)"
                  @mouseleave="highlightChartIndex()"
                  @click="onInsightClick(f)"
                >
                  <span class="finding-badge" :class="`badge--${f.kind}`">{{ f.badge }}</span>
                  <span class="finding-text">{{ f.text }}</span>
                </li>
              </ul>
            </section>

            <!-- Panel 2: Full-Height Multi-Turn AI Chart Copilot / Canvas Stream -->
            <section
              v-show="aiLayout === 'canvas' || railTab === 'chat'"
              class="rail-card chat-card"
              :class="[`chat-card--${aiLayout}`, { 'chat-card--empty': !chatTurns.length }]"
              :aria-label="t('aiCopilot')"
            >
              <div v-if="aiLayout === 'canvas'" class="canvas-headline-row">
                <span class="canvas-ai-badge">✦ {{ t('aiCopilot') }}</span>
                <span class="canvas-headline-text">{{ displayedHeadline || analysis.headline }}</span>
              </div>
              <div ref="chatScrollEl" class="chat-feed">
                <div v-if="!chatTurns.length" class="chat-empty">
                  <div class="chat-empty-emblem" aria-hidden="true">✦</div>
                  <h4 class="chat-empty-title">{{ t('aiCopilot') }}</h4>
                  <p class="chat-empty-sub">{{ aiLayout === 'canvas' ? t('canvasHint') : t('aiEmptyHint') }}</p>
                  <div class="starter-list">
                    <button
                      v-for="example in contextualPrompts" :key="example" type="button"
                      class="starter-card" :disabled="editing || loading"
                      @click="edit(example)"
                    >
                      <span>{{ example }}</span>
                      <span class="starter-arrow" aria-hidden="true">↗</span>
                    </button>
                  </div>
                </div>
                <div
                  v-for="turn in chatTurns" :key="turn.id"
                  class="chat-bubble"
                  :class="[
                    `chat-bubble--${turn.role}`,
                    { 'chat-bubble--warn': turn.unsupported, 'chat-bubble--answer': turn.mode === 'answer' },
                  ]"
                >
                  <template v-if="turn.role === 'assistant'">
                    <span class="ai-avatar" aria-hidden="true">✦</span>
                    <div class="bubble-body">
                      <span v-if="turn.mode === 'answer'" class="answer-mode-tag">{{ t('answerBadge') }}</span>
                      <p class="bubble-text" :class="{ 'typing-cursor': turn.typing }">{{ turn.displayedText || turn.text }}</p>
                      <div v-if="turn.explainData" class="explain-card">
                        <div class="explain-metrics">
                          <span v-if="turn.explainData.ratioToAverage != null" class="explain-chip">{{ t('vsAvg', { n: turn.explainData.ratioToAverage }) }}</span>
                          <span v-if="turn.explainData.shareOfTotalPct != null" class="explain-chip">{{ t('ofTotal', { n: turn.explainData.shareOfTotalPct }) }}</span>
                          <span v-if="turn.explainData.rowCount != null" class="explain-chip">{{ t('recordsCount', { n: turn.explainData.rowCount }) }}</span>
                        </div>
                        <div v-for="grp in turn.explainData.drivers ?? []" :key="grp.dimension" class="driver-group">
                          <span class="driver-title">{{ grp.label }}</span>
                          <div v-for="item in grp.items" :key="item.key" class="driver-row">
                            <span class="driver-label" :title="item.label">{{ item.label }}</span>
                            <span v-if="item.sharePct != null" class="driver-bar-track">
                              <span class="driver-bar-fill" :style="{ width: Math.min(100, Math.max(4, item.sharePct)) + '%' }" />
                            </span>
                            <span class="driver-val">{{ item.sharePct != null ? `${item.sharePct}%` : formatExplorerCell(item.value) }}</span>
                            <button v-if="grp.filterable" type="button" class="driver-filter-btn" :title="t('filterByDriver')" @click="filterByDriver(grp.dimension, item.key)">↗</button>
                          </div>
                        </div>
                      </div>
                      <div v-if="turn.diffs?.length" class="bubble-diffs">
                        <span v-for="pill in visibleDiffs(turn)" :key="pill.key" class="diff-chip diff-chip--sm">{{ pill.label }}</span>
                        <button
                          v-if="turn.diffs.length > 2" type="button" class="diff-more-btn"
                          @click="toggleTurnDiffs(turn.id)"
                        >
                          {{ expandedDiffTurnIds.includes(turn.id) ? t('collapseDiffs') : t('moreDiffs', { n: turn.diffs.length - 2 }) }}
                        </button>
                      </div>
                      <div v-if="turn.snapshotSpec || turn.snapshotView || turn.focusTarget || turn.focusKey || (!turn.unsupported && storyBeats.length)" class="bubble-actions">
                        <button v-if="!turn.unsupported && storyBeats.length" type="button" class="restore-link"
                          @click="startTour(0)">▶ {{ t('animateExplain') }}</button>
                        <button v-if="turn.focusTarget || turn.focusKey" type="button" class="restore-link"
                          @click="replaySpotlight(turn.focusTarget, turn.focusKey)">◎ {{ t('locatePoint') }}</button>
                        <button v-if="turn.snapshotSpec || turn.snapshotView" type="button" class="restore-link"
                          @click="restoreTurnSnapshot(turn)">↺ {{ t('restoreView') }}</button>
                      </div>
                    </div>
                  </template>
                  <p v-else class="bubble-text">{{ turn.displayedText || turn.text }}</p>
                </div>
                <div v-if="editing" class="chat-thinking" role="status">
                  <span class="ai-avatar ai-avatar--thinking" aria-hidden="true">✦</span>
                  <span class="thinking-shimmer">{{ draftStageLabel }}</span>
                </div>
              </div>
              <div class="chat-composer">
                <div v-if="chatTurns.length" class="quick-chips">
                  <button
                    v-for="example in contextualPrompts" :key="example" type="button"
                    class="quick-chip" :disabled="editing || loading"
                    @click="edit(example)"
                  >
                    <span>{{ example }}</span>
                    <span class="chip-arrow" aria-hidden="true">↗</span>
                  </button>
                </div>
                <div class="composer-row">
                  <div class="composer-shell" :class="{ 'composer-shell--busy': editing }">
                    <input
                      v-model="instruction"
                      type="text"
                      class="composer-input"
                      :disabled="editing"
                      :placeholder="t('placeholder')"
                      :aria-label="t('aiCopilot')"
                      @keyup.enter="edit()"
                    >
                    <button
                      type="button"
                      class="composer-send"
                      :class="{ 'composer-send--loading': editing }"
                      :disabled="editing || loading || !instruction.trim()"
                      :aria-label="t('send')"
                      :title="t('send')"
                      @click="edit()"
                    >
                      <span v-if="editing" class="send-spinner" aria-hidden="true" />
                      <svg v-else viewBox="0 0 20 20" width="16" height="16" fill="none" aria-hidden="true">
                        <path d="M10 15.5V4.5M10 4.5L5.25 9.25M10 4.5L14.75 9.25" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
                      </svg>
                    </button>
                  </div>
                </div>
              </div>
            </section>
          </aside>
        </div>
      </template>

      <CompatDrawer v-model="drawer" :append-to-body="!isFullscreen" :title="bucket" size="min(820px, 100vw)">
        <CompatAlert v-if="detailError" type="error" :title="detailError" :closable="false" />
        <template v-else-if="detail">
          <p class="drawer-meta">{{ t('total', { n: detail.totalCount }) }}
            <CompatTag v-if="detail.truncated" type="warning">{{ t('truncated', { n: detail.rows.length }) }}</CompatTag>
          </p>
          <CompatAlert v-if="scopeText(detail.costScope)" type="warning" :title="scopeText(detail.costScope)" :closable="false" />
          <div class="table-wrap">
            <CompatTable :data="detail.rows" stripe size="small">
              <CompatTableColumn v-for="col in detail.columns" :key="col.key" :prop="col.key" :label="col.label" min-width="128">
                <template #default="{ row }">{{ formatExplorerCell(row[col.key]) }}</template>
              </CompatTableColumn>
            </CompatTable>
          </div>
        </template>
        <span v-else>{{ t('loading') }}</span>
      </CompatDrawer>
    </section>
  </Teleport>
</template>

<style scoped>
.studio {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding: 14px;
  min-width: 0;
  border: 1px solid rgba(15, 23, 42, 0.06);
  border-radius: 16px;
  background: #f5f6f8;
  overflow-wrap: anywhere;
}
.studio--fullscreen {
  position: fixed;
  inset: 14px;
  z-index: 2100;
  overflow: auto;
  overscroll-behavior: contain;
  align-content: start;
  grid-auto-rows: max-content;
  background: #f5f6f8;
  box-shadow: 0 24px 64px rgba(15, 23, 42, 0.22);
  border-radius: 16px;
}

.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; }

/* ── Header ── */
.studio-header {
  position: relative;
  z-index: 25;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  padding: 10px 14px;
  border-radius: 14px;
  background: #fff;
  border: 1px solid rgba(15, 23, 42, 0.07);
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 4px 16px rgba(15, 23, 42, 0.025);
}
.studio--fullscreen .studio-header { position: sticky; top: 0; z-index: 25; }
.header-left { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; min-width: 0; }
.header-divider { width: 1px; height: 20px; background: rgba(15, 23, 42, 0.08); flex-shrink: 0; }
.header-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-inline-start: auto; }

.segmented {
  display: inline-flex;
  background: #eef0f4;
  padding: 3px;
  border-radius: 10px;
  gap: 2px;
}
.seg-btn {
  border: 0;
  background: transparent;
  color: #475569;
  font-size: 12.5px;
  font-weight: 500;
  padding: 5px 12px;
  border-radius: 7px;
  cursor: pointer;
  transition: background 180ms ease, color 180ms ease, box-shadow 180ms ease;
}
.seg-btn:hover { color: #0f172a; }
.seg-btn--active {
  background: #111827;
  color: #fff;
  font-weight: 600;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.22);
}

.preset-strip { display: flex; flex-wrap: wrap; gap: 6px; }
.preset-pill {
  border: 1px solid rgba(15, 23, 42, 0.08);
  background: #fff;
  color: #475569;
  font-size: 12px;
  padding: 4px 11px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 160ms ease;
}
.preset-pill:hover { border-color: rgba(15, 23, 42, 0.22); color: #0f172a; background: #f8fafc; }
.preset-pill--active {
  background: #f1f5f9;
  border-color: rgba(15, 23, 42, 0.22);
  color: #0f172a;
  font-weight: 600;
}

/* ── Adaptive Multi-Layout Grid ── */
.layout-switcher {
  display: inline-flex;
  align-items: center;
  background: #eef0f4;
  border: 0;
  border-radius: 10px;
  padding: 3px;
  gap: 2px;
}
.layout-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 0;
  background: transparent;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  padding: 4px 8px;
  border-radius: 7px;
  cursor: pointer;
  white-space: nowrap;
  transition: all 140ms ease;
}
.layout-btn:hover { color: #0f172a; background: rgba(255, 255, 255, 0.6); }
.layout-btn--active {
  background: #fff;
  color: #0f172a;
  font-weight: 600;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.09), 0 1px 1px rgba(15, 23, 42, 0.04);
}
.layout-btn--icon { padding: 4px 7px; font-size: 14px; line-height: 1; }

.studio-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
.studio-grid--dragging { user-select: none; }
.studio-grid--hidden { grid-template-columns: minmax(0, 1fr); }

@media (min-width: 1180px) {
  .studio-grid--right {
    grid-template-columns: minmax(0, 1fr) 10px var(--rail-width, 400px);
    gap: 0;
    align-items: start;
  }
  .studio-grid--right .copilot-rail {
    position: sticky;
    top: 12px;
    align-self: start;
    height: clamp(490px, calc(100vh - 395px), 640px);
    max-height: calc(100vh - 28px);
  }
  .studio--fullscreen .studio-grid--right .copilot-rail {
    height: calc(100vh - 120px);
  }
}

.studio-grid--bottom {
  grid-template-columns: minmax(0, 1fr);
  gap: 0;
}
.studio-grid--bottom .copilot-rail {
  height: var(--bottom-height, 300px);
  overflow: hidden;
}
.studio-grid--bottom .kpi-mini-grid {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.studio-grid--bottom .finding-list {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.studio-grid--bottom .chat-card {
  height: 100%;
  min-height: 0;
}
.studio-grid--bottom .chat-feed {
  min-height: 80px;
  max-height: none;
  flex: 1 1 auto;
}

.studio-grid--canvas {
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
  max-width: 1260px;
  width: 100%;
  margin: 0 auto;
}
.studio-grid--canvas .chart {
  height: clamp(340px, 42vh, 460px);
}
.canvas-insight-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid rgba(15, 23, 42, 0.06);
}
.canvas-kpi-pills { display: flex; flex-wrap: wrap; gap: 6px; }
.canvas-kpi-pill {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  border: 1px solid rgba(15, 23, 42, 0.08);
  background: #fafafa;
  border-radius: 999px;
  padding: 4px 11px;
  cursor: pointer;
  font-size: 12px;
  transition: all 140ms ease;
}
.canvas-kpi-pill:hover { border-color: rgba(79, 70, 229, 0.30); background: #f8f9ff; }
.canvas-kpi-pill--positive { border-color: rgba(16, 185, 129, 0.25); background: #f6fef9; }
.canvas-kpi-pill--warning { border-color: rgba(245, 158, 11, 0.28); background: #fffdf5; }
.ck-label { color: #64748b; font-size: 11px; }
.ck-val { color: #0f172a; font-variant-numeric: tabular-nums; }

.resize-handle {
  display: flex;
  align-items: center;
  justify-content: center;
  touch-action: none;
  z-index: 10;
}
.resize-handle--vertical, .resize-handle--right {
  width: 10px;
  cursor: col-resize;
}
.resize-handle--horizontal, .resize-handle--bottom {
  height: 12px;
  cursor: row-resize;
}
.resize-grip {
  border-radius: 999px;
  background: #cbd5e1;
  transition: background 140ms ease, transform 140ms ease;
}
.resize-handle--right .resize-grip { width: 3px; height: 42px; }
.resize-handle--bottom .resize-grip { width: 48px; height: 3px; }
.resize-handle:hover .resize-grip,
.studio-grid--dragging .resize-grip { background: #2563eb; }
@media (max-width: 1179px) {
  .resize-handle--right { display: none; }
}

.workspace-col { display: grid; gap: 10px; min-width: 0; }

/* ── Ribbon & Chart-Type Switcher ── */
.ribbon {
  display: grid;
  gap: 9px;
  background: #fff;
  border: 1px solid rgba(15, 23, 42, 0.07);
  border-radius: 14px;
  padding: 12px 14px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 4px 16px rgba(15, 23, 42, 0.025);
}
.ribbon-fields {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: end;
}
.ribbon-fields .field-dim { flex: 1.15 1 130px; min-width: 112px; }
.ribbon-fields .field-metric { flex: 1.65 1 185px; min-width: 155px; }
.ribbon-fields .field-std { flex: 1.05 1 125px; min-width: 110px; }
.ribbon-fields .field-compact { flex: 0.65 1 88px; max-width: 116px; min-width: 82px; }
.ribbon-fields label, .filter-drawer label {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 4px;
  min-width: 0;
  font-size: 12px;
  font-weight: 500;
  color: #64748b;
  border-radius: 6px;
}
/* Keep CompatSelect clearable × neatly inside trigger box */
.ribbon-fields label > :deep(.inline-flex),
.filter-drawer label > :deep(.inline-flex) {
  position: relative;
  min-width: 0;
  width: 100%;
  flex-wrap: nowrap;
  overflow: hidden;
  padding: 1px;
}
.ribbon-fields :deep(button[aria-haspopup]),
.filter-drawer :deep(button[aria-haspopup]) { min-width: 0; flex: 1; overflow: hidden; }
.ribbon-fields :deep(button[aria-haspopup] > span:not([data-slot="trailing"])),
.filter-drawer :deep(button[aria-haspopup] > span:not([data-slot="trailing"])) {
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.ribbon-fields :deep(button[aria-haspopup]:has(~ button)),
.filter-drawer :deep(button[aria-haspopup]:has(~ button)) { padding-inline-end: 58px; }
.ribbon-fields :deep(button[aria-haspopup] ~ button),
.filter-drawer :deep(button[aria-haspopup] ~ button) { position: absolute; inset-inline-end: 30px; padding: 4px; }

.ribbon-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding-top: 9px;
  border-top: 1px solid rgba(15, 23, 42, 0.06);
}
.chart-type-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.ribbon-bar-right {
  margin-inline-start: auto;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.diff-inline {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: 999px;
  background: #f5f6ff;
  border: 1px solid rgba(79, 70, 229, 0.16);
  font-size: 11.5px;
}
.type-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid rgba(15, 23, 42, 0.08);
  background: #fff;
  color: #475569;
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: all 150ms ease;
}
.type-pill:hover { border-color: rgba(15, 23, 42, 0.22); color: #0f172a; background: #f8fafc; }
.type-pill--active { background: #111827; border-color: #111827; color: #fff; font-weight: 600; }
.type-glyph { font-size: 12px; line-height: 1; opacity: 0.9; }

.filter-drawer {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(180px, 100%), 1fr));
  gap: 10px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f1f5f9;
  border: 1px solid #dbe4ef;
}
.filter-drawer .costed { display: flex; align-items: center; gap: 8px; min-height: 36px; font-size: 13px; color: #334155; }

/* ── Live Diff Strip ── */
.diff-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: 8px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  font-size: 12px;
}
.diff-label { font-weight: 600; color: #1d4ed8; }
.diff-chip {
  background: #fff;
  border: 1px solid #bfdbfe;
  color: #1e40af;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
}
.diff-chip--sm { font-size: 11px; padding: 1px 6px; }
.diff-undo {
  margin-inline-start: auto;
  border: 0;
  background: transparent;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

/* ── Chart Card ── */
.chart-card {
  position: relative;
  display: grid;
  gap: 10px;
  background: #fff;
  border: 1px solid rgba(15, 23, 42, 0.07);
  border-radius: 14px;
  padding: 18px 18px 14px;
  min-width: 0;
  overflow: hidden;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 4px 16px rgba(15, 23, 42, 0.025);
}
.chart, .chart-skeleton { height: clamp(400px, 52vh, 580px); width: 100%; }
.studio--fullscreen .chart, .studio--fullscreen .chart-skeleton { height: calc(100vh - 260px); min-height: 440px; }

.chart-skeleton {
  display: grid;
  align-items: end;
  padding: 28px 32px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px dashed #e2e8f0;
}
.skeleton-bars { display: flex; align-items: flex-end; gap: 18px; height: 70%; width: 100%; max-width: 760px; margin: 0 auto; }
.skeleton-bar {
  flex: 1;
  border-radius: 6px 6px 0 0;
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 200% 100%;
  height: calc(30% + (var(--bar-idx) % 3) * 23%);
}
.draft-overlay { position: absolute; inset-inline: 0; top: 0; z-index: 6; display: grid; justify-items: center; }
.draft-progress { width: 100%; height: 3px; background: #dbeafe; overflow: hidden; }
.draft-progress::after { content: ''; display: block; width: 38%; height: 100%; background: linear-gradient(90deg, #2563eb, #38bdf8); }
.draft-pill {
  margin-top: 8px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.86);
  color: #fff;
  font-size: 12px;
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.16);
}
.draft-dot { width: 6px; height: 6px; border-radius: 50%; background: #38bdf8; }

.needs-action-card { display: grid; gap: 10px; padding: 12px 0; }
.action-chips { margin-top: 2px; }
.meta-bar, .footer-note {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  color: #64748b;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}
.meta-bar span + span::before { content: '·'; margin-inline-end: 8px; }
.footer-note { border-top: 1px solid rgba(15, 23, 42, 0.06); padding-top: 8px; }

.table-wrap {
  overflow: auto;
  max-height: 55vh;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  font-variant-numeric: tabular-nums;
}
.data-table :deep(tbody tr) { cursor: pointer; }
.drawer-meta { display: flex; align-items: center; gap: 8px; margin: 0 0 10px; font-size: 13px; color: #475569; }

/* ── Right Copilot Rail / Dock / Canvas Stream ── */
.copilot-rail {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  min-height: 0;
}
.copilot-rail--right {
  background: #fff;
  border: 1px solid rgba(15, 23, 42, 0.07);
  border-radius: 14px;
  padding: 12px 14px 12px;
  min-height: 460px;
  overflow: hidden;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 4px 16px rgba(15, 23, 42, 0.025);
}
.copilot-rail--right .chat-feed {
  min-height: 0;
  max-height: none;
  flex: 1 1 auto;
}
.copilot-rail--bottom {
  background: #fff;
  border: 1px solid rgba(15, 23, 42, 0.07);
  border-radius: 14px;
  padding: 12px 16px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03), 0 4px 16px rgba(15, 23, 42, 0.025);
}
.copilot-rail--canvas {
  width: 100%;
  max-width: 920px;
  margin: 0 auto;
}
.rail-tabs-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.06);
  flex-shrink: 0;
}
.rail-tabs {
  display: inline-flex;
  background: #eef0f4;
  padding: 3px;
  border-radius: 10px;
  gap: 2px;
}
.rail-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: 0;
  background: transparent;
  color: #475569;
  font-size: 12.5px;
  font-weight: 500;
  padding: 5px 12px;
  border-radius: 7px;
  cursor: pointer;
  white-space: nowrap;
  transition: all 140ms ease;
}
.rail-tab:hover { color: #0f172a; }
.rail-tab--active {
  background: #fff;
  color: #0f172a;
  font-weight: 600;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.09), 0 1px 1px rgba(15, 23, 42, 0.04);
}
.tab-badge {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: #eef2ff;
  color: #4338ca;
}
.rail-dock-tools { display: flex; align-items: center; gap: 2px; }
.dock-icon-btn {
  border: 0;
  background: transparent;
  color: #64748b;
  width: 26px;
  height: 26px;
  border-radius: 7px;
  cursor: pointer;
  font-size: 13px;
  line-height: 1;
  transition: all 120ms ease;
}
.dock-icon-btn:hover { background: #f1f5f9; color: #0f172a; }
.headline-strip {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 0;
  font-size: 12px;
  color: #334155;
  padding: 7px 11px;
  border-radius: 10px;
  background: #f8f9fc;
  border: 1px solid rgba(15, 23, 42, 0.06);
  flex-shrink: 0;
  min-width: 0;
}
.headline-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: linear-gradient(135deg, #4f46e5, #2563eb);
  flex-shrink: 0;
}
.headline-strip-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}
.rail-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  background: #fff;
  border: 0;
  border-radius: 10px;
  padding: 2px 0 0;
  min-width: 0;
  min-height: 0;
  flex: 1 1 auto;
}
.copilot-rail--canvas .rail-card {
  border: 1px solid rgba(15, 23, 42, 0.07);
  border-radius: 18px;
  padding: 18px 22px 16px;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03), 0 12px 32px rgba(15, 23, 42, 0.05);
}
.analysis-card { overflow-y: auto; }
.canvas-headline-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.06);
}
.canvas-ai-badge {
  font-size: 11.5px;
  font-weight: 600;
  color: #4338ca;
  background: linear-gradient(135deg, #eef2ff, #f5f3ff);
  border: 1px solid rgba(79, 70, 229, 0.16);
  padding: 2px 10px;
  border-radius: 999px;
  white-space: nowrap;
}
.canvas-headline-text { font-size: 12.5px; color: #64748b; }
.answer-mode-tag {
  display: inline-flex;
  align-self: flex-start;
  font-size: 11px;
  font-weight: 600;
  color: #4f46e5;
  background: rgba(79, 70, 229, 0.08);
  border: 0;
  padding: 2px 8px;
  border-radius: 999px;
}
.chat-bubble--answer {
  background: transparent;
  border: 0;
}
.diff-more-btn {
  border: 1px solid rgba(15, 23, 42, 0.10);
  background: #fff;
  color: #334155;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 500;
  padding: 2px 7px;
  cursor: pointer;
  transition: all 140ms ease;
}
.diff-more-btn:hover { background: #f8fafc; border-color: rgba(15, 23, 42, 0.22); }
.rail-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.rail-head h3 { margin: 0; font-size: 13.5px; font-weight: 650; color: #0f172a; letter-spacing: -0.01em; }
.rail-hint { font-size: 11px; color: #94a3b8; }

.kpi-mini-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.kpi-mini {
  display: grid;
  gap: 4px;
  text-align: left;
  padding: 11px 12px;
  border-radius: 12px;
  border: 1px solid rgba(15, 23, 42, 0.07);
  background: #fff;
  min-width: 0;
  transition: transform 150ms ease, border-color 150ms ease, box-shadow 150ms ease;
}
.kpi-mini--positive { background: #fff; border-color: rgba(16, 185, 129, 0.24); }
.kpi-mini--warning { background: #fff; border-color: rgba(245, 158, 11, 0.26); }
.kpi-mini--clickable { cursor: pointer; }
.kpi-mini--clickable:hover { transform: translateY(-1px); border-color: rgba(79, 70, 229, 0.30); box-shadow: 0 6px 16px rgba(15, 23, 42, 0.06); }
.kpi-mini-label { display: inline-flex; align-items: center; gap: 6px; font-size: 11.5px; color: #64748b; }
.tone-dot { width: 6px; height: 6px; border-radius: 999px; flex-shrink: 0; background: #94a3b8; }
.tone-dot--positive { background: #10b981; }
.tone-dot--warning { background: #f59e0b; }
.tone-dot--neutral { background: #94a3b8; }
.kpi-mini-value { font-size: 18px; font-weight: 700; letter-spacing: -0.02em; color: #0f172a; font-variant-numeric: tabular-nums; line-height: 1.25; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kpi-mini-sub { font-size: 11.5px; color: #64748b; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.headline-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: #1e293b;
  padding: 10px 12px;
  border-radius: 11px;
  background: #f8f9fc;
  border: 1px solid rgba(15, 23, 42, 0.06);
}

.finding-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 7px; }
.finding-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid rgba(15, 23, 42, 0.05);
  background: #fafafa;
  font-size: 12.5px;
  line-height: 1.55;
  color: #334155;
  transition: border-color 150ms ease, background 150ms ease;
}
.finding-item--clickable { cursor: pointer; }
.finding-item--clickable:hover { border-color: rgba(79, 70, 229, 0.24); background: #f8f9ff; }
.finding-badge {
  flex: 0 0 auto;
  font-size: 10.5px;
  font-weight: 600;
  padding: 2px 6px;
  border-radius: 5px;
  background: #f1f5f9;
  color: #334155;
}
.badge--peak { background: #ecfdf5; color: #047857; }
.badge--share { background: #fffbeb; color: #b45309; }
.badge--cost { background: #eef2ff; color: #4338ca; }
.badge--trend { background: #f5f3ff; color: #6d28d9; }
.badge--secondary { background: #fdf2f8; color: #be185d; }
.badge--comparison { background: #f0f9ff; color: #0369a1; }

.save-view-wrap { position: relative; }
.share-menu {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 30;
  display: grid;
  gap: 4px;
  min-width: 152px;
  padding: 6px;
  background: #fff;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
}
.swap-btn {
  border: 1px solid #dbeafe;
  background: #f4f8fd;
  color: #1d4ed8;
  font-size: 14px;
  font-weight: 700;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 140ms ease, transform 160ms ease;
}
.swap-btn:hover { background: #dbeafe; transform: rotate(180deg); }
.rail-head-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
.rail-tool-btn {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #334155;
  font-size: 11px;
  font-weight: 500;
  padding: 2px 7px;
  border-radius: 999px;
  cursor: pointer;
  white-space: nowrap;
  transition: all 140ms ease;
}
.rail-tool-btn:hover { border-color: #93c5fd; color: #1d4ed8; background: #eff6ff; }
.rail-tool-btn--active { background: #dbeafe; border-color: #3b82f6; color: #1e40af; font-weight: 600; }
.story-glow {
  border-color: #2563eb !important;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.16);
  background: #eff6ff !important;
}
.bubble-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.chat-card--empty { grid-template-rows: auto auto auto; }
.chat-card--empty .chat-feed { min-height: 0; max-height: none; }
.save-popover {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px;
  width: 240px;
  background: #fff;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
}
.saved-pill {
  display: inline-flex;
  align-items: center;
  border: 1px solid #fde68a;
  background: #fffbeb;
  color: #92400e;
  border-radius: 999px;
  overflow: hidden;
  font-size: 12px;
}
.saved-pill-main {
  border: 0;
  background: transparent;
  color: inherit;
  padding: 4px 8px 4px 10px;
  cursor: pointer;
  font-weight: 500;
}
.saved-pill-del {
  border: 0;
  border-left: 1px solid #fde68a;
  background: transparent;
  color: #b45309;
  padding: 4px 7px;
  cursor: pointer;
  line-height: 1;
}
.ribbon-toggle, .mini-toggle {
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #fff;
  color: #475569;
  font-size: 12px;
  font-weight: 500;
  padding: 6px 10px;
  border-radius: 7px;
  cursor: pointer;
  white-space: nowrap;
  transition: all 150ms ease;
}
.mini-toggle { padding: 3px 10px; border-radius: 999px; }
.ribbon-toggle--active, .mini-toggle--active {
  background: #eef2ff;
  border-color: rgba(79, 70, 229, 0.34);
  color: #4338ca;
  font-weight: 600;
}
.active-chips-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  padding-top: 4px;
}
.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #1e40af;
  font-size: 11.5px;
}
.filter-chip--exclude { background: #fff1f2; border-color: #fecdd3; color: #be123c; }
.filter-chip-x {
  border: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  padding: 0 2px;
  font-size: 13px;
  line-height: 1;
  opacity: 0.78;
}
.clear-chips-btn {
  border: 0;
  background: transparent;
  color: #64748b;
  font-size: 11.5px;
  cursor: pointer;
  padding: 2px 4px;
}
.clear-chips-btn:hover { color: #0f172a; text-decoration: underline; }
.showme-pill {
  font-size: 11.5px;
  color: #0369a1;
  background: #e0f2fe;
  border: 1px solid #bae6fd;
  padding: 2px 8px;
  border-radius: 999px;
}
.point-popover {
  position: absolute;
  z-index: 15;
  width: 208px;
  padding: 10px;
  border-radius: 10px;
  background: #fff;
  border: 1px solid #cbd5e1;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.16);
  display: grid;
  gap: 8px;
}
.point-popover-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.point-popover-title { font-size: 12px; font-weight: 700; color: #0f172a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.point-popover-close { border: 0; background: transparent; color: #64748b; cursor: pointer; font-size: 15px; line-height: 1; }
.point-popover-actions { display: grid; gap: 5px; }
.pop-btn {
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #1e293b;
  font-size: 12px;
  font-weight: 500;
  padding: 5px 8px;
  border-radius: 6px;
  cursor: pointer;
  text-align: left;
  transition: background 140ms ease, border-color 140ms ease;
}
.pop-btn:hover { background: #eff6ff; border-color: #93c5fd; }
.pop-btn--primary { background: #1b65a8; border-color: #1b65a8; color: #fff; }
.pop-btn--primary:hover { background: #155794; border-color: #155794; }
.pop-btn--danger { color: #be123c; background: #fff1f2; border-color: #fecdd3; }
.pop-btn--danger:hover { background: #ffe4e6; border-color: #fda4af; }

/* ── Editorial AI Chat Thread & Floating Composer ── */
.chat-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
  flex: 1 1 auto;
}
.chat-feed {
  display: flex;
  flex-direction: column;
  gap: 14px;
  overflow-y: auto;
  padding: 8px 4px 12px;
  min-height: 300px;
  max-height: 560px;
  flex: 1 1 auto;
  scrollbar-width: thin;
  scrollbar-color: rgba(15, 23, 42, 0.16) transparent;
}
.chat-feed::-webkit-scrollbar { width: 5px; }
.chat-feed::-webkit-scrollbar-thumb { background: rgba(15, 23, 42, 0.14); border-radius: 999px; }
.chat-feed::-webkit-scrollbar-track { background: transparent; }

.chat-card--canvas .chat-feed {
  min-height: 96px;
  max-height: 400px;
  gap: 18px;
}
.chat-card--canvas .chat-composer {
  position: sticky;
  bottom: 0;
  background: linear-gradient(to top, #ffffff 82%, rgba(255, 255, 255, 0));
  padding: 14px 0 2px;
  border-top: 0;
}
.chat-card--canvas .chat-bubble--user {
  max-width: 72%;
  padding: 10px 16px;
  font-size: 13.5px;
}
.chat-card--canvas .chat-bubble--assistant {
  font-size: 13.8px;
  line-height: 1.7;
}
.chat-card--empty .chat-feed { min-height: 0; flex: 1 1 auto; }

.chat-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: 12px 8px 6px;
  gap: 6px;
  background: radial-gradient(ellipse at top, rgba(79, 70, 229, 0.06), transparent 68%);
  border-radius: 14px;
}
.chat-empty-emblem {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  font-size: 17px;
  color: #4f46e5;
  background: linear-gradient(135deg, #eef2ff, #e0e7ff);
  border: 1px solid rgba(79, 70, 229, 0.16);
  box-shadow: 0 4px 14px rgba(79, 70, 229, 0.10);
}
.chat-empty-title {
  margin: 2px 0 0;
  font-size: 14.5px;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.01em;
}
.chat-empty-sub {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: #64748b;
  max-width: 320px;
}
.starter-list {
  display: grid;
  gap: 6px;
  width: 100%;
  margin-top: 8px;
}
.starter-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  text-align: left;
  width: 100%;
  padding: 7px 11px;
  border-radius: 10px;
  border: 1px solid rgba(15, 23, 42, 0.08);
  background: #fff;
  color: #334155;
  font-size: 12.5px;
  line-height: 1.4;
  cursor: pointer;
  transition: all 150ms ease;
}
.starter-card:hover:not(:disabled) {
  border-color: rgba(79, 70, 229, 0.28);
  color: #0f172a;
  background: #fafbff;
  transform: translateY(-1px);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
}
.starter-card:disabled { opacity: 0.5; cursor: not-allowed; }
.starter-arrow { color: #94a3b8; font-size: 12px; flex-shrink: 0; transition: transform 150ms ease, color 150ms ease; }
.starter-card:hover:not(:disabled) .starter-arrow { color: #4f46e5; transform: translate(1px, -1px); }

.chat-bubble { min-width: 0; }
.chat-bubble--user {
  align-self: flex-end;
  max-width: 84%;
  padding: 9px 14px;
  border-radius: 16px 16px 4px 16px;
  background: #f1f3f7;
  border: 1px solid rgba(15, 23, 42, 0.06);
  color: #0f172a;
  font-size: 13px;
  line-height: 1.55;
}
.chat-bubble--assistant {
  align-self: stretch;
  max-width: 100%;
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 10px;
  align-items: start;
  padding: 4px 2px;
  background: transparent;
  border: 0;
  border-radius: 0;
  color: #1e293b;
  font-size: 13.2px;
  line-height: 1.65;
}
.chat-bubble--warn {
  background: #fffcf0;
  border: 1px solid rgba(217, 119, 6, 0.22);
  border-radius: 12px;
  padding: 10px 12px;
  color: #92400e;
}
.ai-avatar {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  display: grid;
  place-items: center;
  font-size: 12px;
  color: #4f46e5;
  background: linear-gradient(135deg, #eef2ff, #e0e7ff);
  border: 1px solid rgba(79, 70, 229, 0.16);
  margin-top: 1px;
  flex-shrink: 0;
}
.ai-avatar--thinking { animation: avatarPulse 1.4s ease-in-out infinite; }
.bubble-body { display: flex; flex-direction: column; gap: 7px; min-width: 0; }
.bubble-text { margin: 0; }
.bubble-diffs { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 1px; }
.bubble-diffs .diff-chip {
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.08);
  color: #475569;
  border-radius: 6px;
  font-size: 11px;
  padding: 2px 7px;
}
.bubble-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 2px; }
.restore-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid transparent;
  background: transparent;
  padding: 3px 8px;
  border-radius: 7px;
  font-size: 11.5px;
  font-weight: 500;
  color: #64748b;
  cursor: pointer;
  transition: all 140ms ease;
}
.restore-link:hover {
  background: #f1f5f9;
  border-color: rgba(15, 23, 42, 0.06);
  color: #0f172a;
}

.chat-thinking {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  padding: 4px 2px;
}
.thinking-shimmer {
  font-size: 12.5px;
  font-weight: 500;
  background: linear-gradient(90deg, #64748b 0%, #4f46e5 50%, #64748b 100%);
  background-size: 200% 100%;
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  animation: shimmerText 1.6s ease-in-out infinite;
}

.chat-composer {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid rgba(15, 23, 42, 0.06);
  flex-shrink: 0;
}
.quick-chips { display: flex; flex-wrap: wrap; gap: 5px; }
.quick-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 1px solid rgba(15, 23, 42, 0.08);
  background: #f8fafc;
  color: #475569;
  font-size: 11.5px;
  padding: 4px 10px;
  border-radius: 999px;
  cursor: pointer;
  transition: all 140ms ease;
}
.quick-chip:hover:not(:disabled) {
  background: #fff;
  border-color: rgba(15, 23, 42, 0.20);
  color: #0f172a;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.05);
}
.quick-chip:disabled { opacity: 0.5; cursor: not-allowed; }
.chip-arrow { color: #94a3b8; font-size: 10.5px; }
.composer-row { display: flex; align-items: center; width: 100%; }
.composer-shell {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  background: #fff;
  border: 1px solid rgba(15, 23, 42, 0.12);
  border-radius: 16px;
  padding: 5px 6px 5px 14px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
  transition: border-color 160ms ease, box-shadow 160ms ease;
}
.composer-shell:focus-within {
  border-color: rgba(79, 70, 229, 0.50);
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.10), 0 4px 16px rgba(15, 23, 42, 0.06);
}
.composer-shell--busy { background: #fafafa; }
.composer-input {
  flex: 1 1 0;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  font-size: 13px;
  line-height: 1.5;
  color: #0f172a;
  padding: 5px 0;
}
.composer-input::placeholder { color: #94a3b8; }
.composer-send {
  width: 34px;
  height: 34px;
  border-radius: 999px;
  border: 0;
  background: #111827;
  color: #fff;
  display: grid;
  place-items: center;
  flex-shrink: 0;
  cursor: pointer;
  transition: transform 140ms ease, background 140ms ease, opacity 140ms ease;
}
.composer-send:hover:not(:disabled) { background: #1f2937; transform: translateY(-1px); }
.composer-send:disabled { background: #e2e8f0; color: #94a3b8; cursor: not-allowed; transform: none; }
.composer-send--loading { background: #4f46e5; color: #fff; }
.send-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(255, 255, 255, 0.35);
  border-top-color: #fff;
  border-radius: 999px;
  animation: spinSend 0.7s linear infinite;
}
@keyframes spinSend { to { transform: rotate(360deg); } }
@keyframes shimmerText { 0% { background-position: 200% 0; } 100% { background-position: -200% 0; } }
@keyframes avatarPulse { 50% { transform: scale(0.92); opacity: 0.78; } }
@keyframes storyBar { from { transform: scaleX(0); } to { transform: scaleX(1); } }

/* ── Floating Glassmorphic Story HUD ── */
.story-hud {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  padding: 9px 12px 12px;
  border-radius: 12px;
  background: rgba(15, 23, 42, 0.90);
  backdrop-filter: blur(10px);
  color: #f8fafc;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.16);
  overflow: hidden;
  z-index: 8;
}
.story-hud-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px 8px;
  min-width: 0;
  flex: 1 1 280px;
}
.story-hud-spark { color: #a5b4fc; font-size: 13px; flex-shrink: 0; }
.story-hud-step {
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.12);
  color: #e2e8f0;
  flex-shrink: 0;
}
.story-hud-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 5px;
  background: rgba(99, 102, 241, 0.28);
  color: #c7d2fe;
  flex-shrink: 0;
}
.story-hud-caption {
  font-size: 13px;
  line-height: 1.45;
  color: #f8fafc;
  min-width: 0;
}
.story-hud-controls { display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0; }
.hud-btn {
  width: 26px;
  height: 26px;
  border: 0;
  border-radius: 7px;
  background: rgba(255, 255, 255, 0.10);
  color: #f1f5f9;
  font-size: 13px;
  line-height: 1;
  display: grid;
  place-items: center;
  cursor: pointer;
  transition: background 140ms ease;
}
.hud-btn:hover { background: rgba(255, 255, 255, 0.22); }
.story-hud-progress {
  position: absolute;
  inset-inline: 0;
  bottom: 0;
  height: 2.5px;
  background: rgba(255, 255, 255, 0.12);
}
.story-hud-bar {
  display: block;
  width: 100%;
  height: 100%;
  transform-origin: left center;
  background: linear-gradient(90deg, #6366f1, #38bdf8);
  animation: storyBar 2.8s linear forwards;
}
.story-hud-bar--paused { animation-play-state: paused; }

/* ── Maturity Pack: Date Quick Pills, Actionable Empty, Attribution Card ── */
.date-quick-pills {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px;
  background: #f1f5f9;
  border-radius: 999px;
  margin-inline-end: 4px;
}
.date-pill {
  border: 0;
  background: transparent;
  color: #475569;
  font-size: 11px;
  font-weight: 500;
  padding: 2px 8px;
  border-radius: 999px;
  cursor: pointer;
  white-space: nowrap;
  transition: all 130ms ease;
}
.date-pill:hover { background: #fff; color: #0f172a; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08); }
.pop-btn--explain {
  background: linear-gradient(135deg, #eef2ff, #f5f3ff);
  border-color: rgba(79, 70, 229, 0.25);
  color: #4338ca;
  font-weight: 600;
}
.pop-btn--explain:hover { background: #e0e7ff; border-color: rgba(79, 70, 229, 0.45); }
.actionable-empty { display: grid; justify-items: center; gap: 10px; padding: 12px 0; }
.empty-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; }
.inline-action-link {
  border: 0;
  background: transparent;
  color: #4f46e5;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  padding: 0 4px;
}
.inline-action-link:hover { text-decoration: underline; }
.explain-card {
  display: grid;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 11px;
  background: #f8f9fc;
  border: 1px solid rgba(15, 23, 42, 0.06);
}
.explain-metrics { display: flex; flex-wrap: wrap; gap: 5px; }
.explain-chip {
  font-size: 11px;
  font-weight: 600;
  color: #4338ca;
  background: rgba(79, 70, 229, 0.08);
  padding: 2px 7px;
  border-radius: 999px;
}
.driver-group { display: grid; gap: 4px; }
.driver-title { font-size: 11px; font-weight: 600; color: #64748b; }
.driver-row {
  display: grid;
  grid-template-columns: minmax(70px, 1fr) 64px auto auto;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: #1e293b;
}
.driver-label { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.driver-bar-track { height: 5px; border-radius: 999px; background: rgba(15, 23, 42, 0.08); overflow: hidden; }
.driver-bar-fill { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg, #6366f1, #3b82f6); }
.driver-val { font-size: 11.5px; font-weight: 600; font-variant-numeric: tabular-nums; color: #0f172a; }
.driver-filter-btn {
  border: 0;
  background: transparent;
  color: #64748b;
  font-size: 11.5px;
  cursor: pointer;
  padding: 0 3px;
}
.driver-filter-btn:hover { color: #4f46e5; }

.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
.pulse { outline: 2px solid #1b65a8; outline-offset: 2px; }

/* ── Progressive Build-Up Animations ── */
@media (prefers-reduced-motion: no-preference) {
  .build-step { animation: studioRise 420ms cubic-bezier(0.22, 1, 0.36, 1) both; animation-delay: var(--build-delay, 0ms); }
  @keyframes studioRise {
    from { opacity: 0; transform: translateY(10px); }
    to { opacity: 1; transform: translateY(0); }
  }
  .finding-item { animation: findingIn 320ms cubic-bezier(0.22, 1, 0.36, 1) both; animation-delay: var(--finding-delay, 0ms); }
  @keyframes findingIn {
    from { opacity: 0; transform: translateX(8px); }
    to { opacity: 1; transform: translateX(0); }
  }
  .studio--fullscreen { animation: studioZoom 220ms cubic-bezier(0.22, 1, 0.36, 1) both; }
  @keyframes studioZoom {
    from { opacity: 0; transform: scale(0.985); }
    to { opacity: 1; transform: scale(1); }
  }
  .skeleton-bar { animation: skeletonShimmer 1.4s ease-in-out infinite, skeletonRise 600ms cubic-bezier(0.22, 1, 0.36, 1) both; animation-delay: calc(var(--bar-idx) * 80ms); }
  @keyframes skeletonShimmer { 0% { background-position: 200% 0; } 100% { background-position: -200% 0; } }
  @keyframes skeletonRise { from { transform: scaleY(0.18); transform-origin: bottom; opacity: 0.4; } to { transform: scaleY(1); transform-origin: bottom; opacity: 1; } }
  .draft-progress::after { animation: draftSlide 1.2s ease-in-out infinite; }
  @keyframes draftSlide { 0% { transform: translateX(-100%); } 100% { transform: translateX(300%); } }
  .draft-dot { animation: dotPulse 900ms ease-in-out infinite; }
  @keyframes dotPulse { 50% { opacity: 0.3; transform: scale(0.7); } }
  .typing-cursor::after { content: '▍'; margin-inline-start: 2px; color: #2563eb; animation: cursorBlink 720ms steps(2, start) infinite; }
  @keyframes cursorBlink { to { opacity: 0; } }
  .explorer-reveal-enter-active, .explorer-reveal-leave-active { transition: opacity 240ms ease, transform 240ms cubic-bezier(0.22, 1, 0.36, 1); }
  .explorer-reveal-enter-from, .explorer-reveal-leave-to { opacity: 0; transform: translateY(6px); }
  .pulse { animation: glow 1s ease-in-out 2; }
  @keyframes glow { 50% { outline-color: rgba(27, 101, 168, 0.25); } }
}

@media (max-width: 640px) {
  .studio { padding: 10px; }
  .ribbon-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .chart-card { padding: 12px; }
}
</style>
