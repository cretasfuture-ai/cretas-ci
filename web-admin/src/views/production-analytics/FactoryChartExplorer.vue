<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import {
  CompatAlert, CompatButton, CompatDrawer, CompatEmpty, CompatInput, CompatOption,
  CompatSelect, CompatTable, CompatTableColumn, CompatTag,
} from '@/components/compat';
import {
  aiEditFactoryExplorer, drilldownFactoryExplorer, getFactoryExplorerCatalog, queryFactoryExplorer,
  type ExplorerCatalogData, type ExplorerCostScope, type ExplorerDatasetKind, type ExplorerDrilldownData,
  type ExplorerPatch, type ExplorerQueryData, type ExplorerResponse, type FactoryChartSpec,
} from '@/api/smartbi/factoryExplorer';
import { i18n } from '@/i18n';
import echarts from '@/utils/echarts';
import {
  applySpecPatch, diffChangedControls, pushSpecHistory, sanitizeSpecForCatalog, type ExplorerControl,
} from './factoryChartExplorerState';
import { deriveExplorerTable, enhanceExplorerOption, formatExplorerCell, matchesPresetSpec } from './explorerChartEnhance';

const props = defineProps<{
  factoryId: string;
  dateRange: [string, string] | string[];
  defaultDatasetKind?: ExplorerDatasetKind;
  canViewPrice?: boolean;
}>();
const t = (key: string, params: Record<string, number> = {}) => i18n.global.t('common.chartExplorer.' + key, params);
const catalog = shallowRef<ExplorerCatalogData>();
const spec = shallowRef<FactoryChartSpec>();
const history = shallowRef<FactoryChartSpec[]>([]);
const queryData = shallowRef<ExplorerQueryData>();
const loading = ref(false);
const retryDataset = ref<string>();
const failure = ref('');
const showTable = ref(false);
const tableEl = ref<HTMLElement>();
watch(showTable, visible => {
  if (visible) tableEl.value?.scrollIntoView({ block: 'nearest' });
}, { flush: 'post' });
const isFullscreen = ref(false);
const derivedTable = computed(() => {
  const data = queryData.value;
  const c = catalog.value;
  if (data?.status !== 'ok' || !c) return { columns: [], rows: [] };
  const labels = Object.fromEntries([...c.dimensions, ...c.seriesBy, ...c.metrics].map(o => [o.id, o.label]));
  return deriveExplorerTable(data, labels);
});
const instruction = ref('');
const editing = ref(false);
const banner = ref('');
const displayedBanner = ref('');
const typingBanner = ref(false);
let typingTimer: ReturnType<typeof setInterval> | undefined;
const unsupported = ref(false);
const highlightedControls = ref<ExplorerControl[]>([]);
let pulseTimer: ReturnType<typeof setTimeout> | undefined;
const chartEl = ref<HTMLElement>();
const drawer = ref(false);
const bucket = ref('');
const detail = shallowRef<ExplorerDrilldownData>();
const detailError = ref('');
let revision = 0;
let detailRevision = 0;

const prefersReducedMotion = () =>
  typeof window !== 'undefined' && Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);

function stopTyping() {
  if (typingTimer !== undefined) {
    clearInterval(typingTimer);
    typingTimer = undefined;
  }
  typingBanner.value = false;
}

watch(banner, text => {
  stopTyping();
  if (!text) {
    displayedBanner.value = '';
    return;
  }
  if (prefersReducedMotion()) {
    displayedBanner.value = text;
    return;
  }
  const step = Math.max(1, Math.ceil(text.length / 36));
  let index = 0;
  displayedBanner.value = '';
  typingBanner.value = true;
  typingTimer = setInterval(() => {
    index = Math.min(text.length, index + step);
    displayedBanner.value = text.slice(0, index);
    if (index >= text.length) stopTyping();
  }, 20);
});

const kind = computed<ExplorerDatasetKind>(() =>
  (catalog.value?.dataset === 'external_cost' ? 'cost' : props.defaultDatasetKind ?? 'production'));
const metricIds = computed(() => spec.value?.y.map(y => y.metric) ?? []);
const examples = computed(() => [1, 2, 3].map(n => t(kind.value + 'Example' + n)));
const coverage = computed(() => {
  const c = queryData.value?.coverage;
  if (!c) return '';
  return [
    c.totalRows != null && t('total', { n: c.totalRows }),
    c.validRows != null && t('valid', { n: c.validRows }),
    c.excludedUncosted != null && t('excluded', { n: c.excludedUncosted }), c.note,
  ].filter(Boolean).join(' · ');
});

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

function clearEdit() {
  clearTimeout(pulseTimer);
  stopTyping();
  highlightedControls.value = [];
  banner.value = '';
  displayedBanner.value = '';
  editing.value = false;
}
function invalidate() {
  clearEdit();
  failure.value = '';
  drawer.value = false;
  detailRevision++;
  detail.value = undefined;
  queryData.value = undefined;
  loading.value = true;
  return ++revision;
}

async function runQuery(next: FactoryChartSpec, result?: ExplorerQueryData | null) {
  const id = invalidate();
  spec.value = next;
  try {
    if (!next.y.length) throw new Error(t('noMetrics'));
    const data = result ?? unwrap(await queryFactoryExplorer({ factoryId: props.factoryId, spec: next }));
    if (id !== revision) return;
    queryData.value = data;
    if (data.status === 'ok' && data.resolvedSpec) spec.value = data.resolvedSpec;
  } catch (error) {
    if (id === revision) failure.value = errorMessage(error);
  } finally {
    if (id === revision) loading.value = false;
  }
}

async function loadCatalog(dataset?: string, restore?: FactoryChartSpec) {
  const id = invalidate();
  retryDataset.value = dataset;
  catalog.value = undefined;
  spec.value = undefined;
  showTable.value = false;
  instruction.value = '';
  const [startDate, endDate] = props.dateRange;
  try {
    if (!props.factoryId || !startDate || !endDate) throw new Error(t('missingRange'));
    const data = unwrap(await getFactoryExplorerCatalog({ factoryId: props.factoryId, startDate, endDate, dataset }));
    if (id !== revision) return;
    const preferred = props.defaultDatasetKind === 'cost'
      ? data.datasets.find(d => d.id === 'external_cost')
      : data.datasets.find(d => d.id !== 'external_cost');
    if (!dataset && preferred && preferred.id !== data.dataset) return loadCatalog(preferred.id);
    const metrics = data.metrics.filter(m => !m.requiresPrice || props.canViewPrice);
    const available = { ...data, metrics, presets: data.presets.filter(p =>
      p.spec.y.every(y => metrics.some(m => m.id === y.metric))) };
    catalog.value = available;
    await runQuery(sanitizeSpecForCatalog(restore ?? data.defaultSpec, available));
  } catch (error) {
    if (id === revision) failure.value = errorMessage(error);
  } finally {
    if (id === revision) loading.value = false;
  }
}

watch(() => [props.factoryId, ...props.dateRange, props.defaultDatasetKind, props.canViewPrice], () => {
  history.value = [];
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
  if (changed.length) history.value = pushSpecHistory(history.value, current);
  if (next.dataset !== current.dataset) return loadCatalog(next.dataset, next);
  return runQuery(next, result);
}
function undo() {
  const previous = history.value.at(-1);
  if (!previous) return;
  history.value = history.value.slice(0, -1);
  if (previous.dataset !== catalog.value?.dataset) void loadCatalog(previous.dataset, previous);
  else void runQuery(previous);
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

async function edit() {
  const current = spec.value;
  const text = instruction.value.trim();
  if (!current || editing.value || loading.value || !text) return;
  clearEdit();
  editing.value = true;
  const id = revision;
  try {
    const data = unwrap(await aiEditFactoryExplorer({
      factoryId: props.factoryId, currentSpec: current, instruction: text, locale: i18n.global.locale.value,
    }));
    if (id !== revision) return;
    if (data.unsupportedReason) {
      unsupported.value = true;
      banner.value = data.unsupportedReason;
      return;
    }
    const pending = change(data.patch, data.result);
    const editId = revision;
    await pending;
    if (editId !== revision || !spec.value) return;
    const changed = diffChangedControls(current, spec.value);
    unsupported.value = !changed.length;
    banner.value = data.summary;
    instruction.value = '';
    highlightedControls.value = changed;
    pulseTimer = setTimeout(() => { highlightedControls.value = []; }, 2000);
  } catch (error) {
    if (id === revision) {
      unsupported.value = true;
      banner.value = errorMessage(error);
    }
  } finally {
    if (id === revision) editing.value = false;
  }
}

function onTableRowClick(row: Record<string, unknown>) {
  if (typeof row._xValue !== 'string') return;
  void drill({
    xValue: row._xValue, seriesValue: typeof row._seriesValue === 'string' ? row._seriesValue : undefined,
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

watch([chartEl, queryData], ([el, data], _, cleanup) => {
  if (!el || data?.status !== 'ok' || !data.echartsOption) return;
  const chart = echarts.init(el, 'cretas');
  const current = data.resolvedSpec ?? spec.value!;
  const option = data.echartsOption;
  let narrow = el.clientWidth <= 768;
  const reduced = prefersReducedMotion();
  chart.setOption(enhanceExplorerOption(option, current, narrow, reduced), true);
  chart.on('click', params => { void drill(params); });
  const observer = new ResizeObserver(() => {
    const next = el.clientWidth <= 768;
    if (narrow !== next) {
      narrow = next;
      chart.setOption(enhanceExplorerOption(option, current, narrow, reduced), true);
    }
    chart.resize();
  });
  observer.observe(el);
  cleanup(() => {
    observer.disconnect();
    chart.dispose();
  });
}, { flush: 'post' });

function exitOnEscape(event: KeyboardEvent) {
  if (event.key === 'Escape' && !event.defaultPrevented && !drawer.value) isFullscreen.value = false;
}

watch(isFullscreen, (open, _, cleanup) => {
  if (!open) return;
  window.addEventListener('keydown', exitOnEscape);
  cleanup(() => window.removeEventListener('keydown', exitOnEscape));
});

onBeforeUnmount(() => {
  revision++;
  detailRevision++;
  clearTimeout(pulseTimer);
  stopTyping();
});
</script>

<template>
  <Teleport to="body" :disabled="!isFullscreen">
  <section class="explorer" :class="{ 'explorer--fullscreen': isFullscreen }" :aria-busy="loading">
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
      <div class="row toolbar build-step" style="--build-delay: 0ms">
        <div v-if="catalog.datasets.length > 1" class="row" :class="{ pulse: highlightedControls.includes('dataset') }">
          <CompatButton v-for="d in catalog.datasets" :key="d.id" round
            :type="spec.dataset === d.id ? 'primary' : 'default'" :aria-pressed="spec.dataset === d.id"
            @click="switchDataset(d.id)">{{ d.label }}</CompatButton>
        </div>
        <div class="row actions">
          <CompatButton v-if="derivedTable.rows.length" :aria-expanded="showTable" @click="showTable = !showTable">
            {{ t(showTable ? 'hideTable' : 'showTable') }}
          </CompatButton>
          <CompatButton :aria-pressed="isFullscreen" @click="isFullscreen = !isFullscreen">
            {{ t(isFullscreen ? 'exitFullscreen' : 'fullscreen') }}
          </CompatButton>
          <CompatButton :disabled="!history.length" @click="undo">↶ {{ t('undo') }}</CompatButton>
          <CompatButton @click="replaceSpec(sanitizeSpecForCatalog(catalog.defaultSpec, catalog))">{{ t('reset') }}</CompatButton>
        </div>
      </div>
      <div v-if="catalog.presets.length" class="row presets build-step" style="--build-delay: 55ms">
        <CompatButton v-for="p in catalog.presets" :key="p.id" size="small" round
          :type="matchesPresetSpec(spec, p.spec) ? 'primary' : 'default'" :plain="matchesPresetSpec(spec, p.spec)"
          :aria-pressed="matchesPresetSpec(spec, p.spec)" @click="replaceSpec(p.spec)">{{ p.label }}</CompatButton>
      </div>
      <div class="control-panel build-step" style="--build-delay: 110ms">
        <div role="group" :aria-label="t('axisGroup')" class="band">
          <h3>{{ t('axisGroup') }}</h3>
          <div class="controls">
            <label :class="{ pulse: highlightedControls.includes('x') }">{{ t('x') }}
              <CompatSelect :teleported="!isFullscreen" :model-value="spec.x.dimension" @update:model-value="change({ x: { dimension: $event } })">
                <CompatOption v-for="o in catalog.dimensions" :key="o.id" :label="o.label" :value="o.id" />
              </CompatSelect>
            </label>
            <label v-if="spec.x.dimension === 'date'" :class="{ pulse: highlightedControls.includes('timeGrain') }">{{ t('timeGrain') }}
              <CompatSelect :teleported="!isFullscreen" :model-value="spec.x.timeGrain" @update:model-value="change({ x: { timeGrain: $event } })">
                <CompatOption v-for="o in catalog.timeGrains" :key="o.id" :label="o.label" :value="o.id" />
              </CompatSelect>
            </label>
            <label :class="{ pulse: highlightedControls.includes('y') }">{{ t('y') }}
              <CompatSelect :teleported="!isFullscreen" :model-value="metricIds" multiple collapse-tags collapse-tags-tooltip @update:model-value="changeMetrics">
                <CompatOption v-for="o in catalog.metrics" :key="o.id" :label="o.label" :value="o.id"
                  :disabled="metricIds.includes(o.id) ? metricIds.length === 1 : metricIds.length >= 3" />
              </CompatSelect>
            </label>
            <label :class="{ pulse: highlightedControls.includes('seriesBy') }">{{ t('seriesBy') }}
              <CompatSelect :teleported="!isFullscreen" :model-value="spec.seriesBy" @update:model-value="change({ seriesBy: $event })">
                <CompatOption v-for="o in catalog.seriesBy" :key="o.id" :label="o.label" :value="o.id" />
              </CompatSelect>
            </label>
            <label :class="{ pulse: highlightedControls.includes('chartType') }">{{ t('chartType') }}
              <CompatSelect :teleported="!isFullscreen" :model-value="spec.chartType" @update:model-value="change({ chartType: $event })">
                <CompatOption v-for="o in catalog.chartTypes" :key="o.id" :label="o.label" :value="o.id" />
              </CompatSelect>
            </label>
          </div>
        </div>
        <div role="group" :aria-label="t('filterGroup')" class="band">
          <h3>{{ t('filterGroup') }}</h3>
          <div class="controls">
            <label :class="{ pulse: highlightedControls.includes('unit') }">{{ t('unit') }}
              <CompatSelect :teleported="!isFullscreen" :model-value="spec.filters.unit" clearable :placeholder="t('all')"
                @update:model-value="change({ filters: { unit: $event ?? null } })">
                <CompatOption v-for="o in catalog.units" :key="o.unit" :label="(o.unit || t('unknownUnit')) + ' (' + o.rowCount + ')'" :value="o.unit" />
              </CompatSelect>
            </label>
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
            <label :class="{ pulse: highlightedControls.includes('sort') }">{{ t('sort') }}
              <CompatSelect :teleported="!isFullscreen" :model-value="(spec.sort.by === 'x' ? 'x' : 'metric') + '-' + spec.sort.order"
                @update:model-value="change({ sort: { by: $event.startsWith('x-') ? 'x' : 'y', order: $event.endsWith('asc') ? 'asc' : 'desc' } })">
                <CompatOption v-for="key in ['x-asc', 'x-desc', 'metric-desc', 'metric-asc']" :key="key" :value="key" :label="t(key)" />
              </CompatSelect>
            </label>
            <label :class="{ pulse: highlightedControls.includes('topN') }">{{ t('topN') }}
              <CompatSelect :teleported="!isFullscreen" :model-value="spec.topN ?? 0" @update:model-value="change({ topN: $event || null })">
                <CompatOption v-for="n in [5, 10, 15, 20, 0]" :key="n" :value="n" :label="n ? String(n) : t('all')" />
              </CompatSelect>
            </label>
            <label v-if="kind === 'cost'" class="costed" :class="{ pulse: highlightedControls.includes('onlyCosted') }">
              <input type="checkbox" :checked="spec.filters.onlyCosted" @change="change({ filters: { onlyCosted: !spec.filters.onlyCosted } })">
              {{ t('onlyCosted') }}
            </label>
          </div>
        </div>
      </div>
      <div class="chart-stage build-step" style="--build-delay: 175ms">
        <div v-if="editing" class="draft-progress" aria-hidden="true" />
        <div v-if="loading" class="chart-skeleton" role="status" :aria-label="t('loading')">
          <span class="sr-only">{{ t('loading') }}</span>
          <div class="skeleton-bars" aria-hidden="true">
            <span v-for="n in 5" :key="n" class="skeleton-bar" :style="{ '--bar-idx': n }" />
          </div>
        </div>
        <template v-else-if="queryData">
          <template v-if="queryData.status === 'ok' && queryData.echartsOption">
            <div ref="chartEl" class="chart" />
            <div class="row meta">
              <span>{{ t('buckets', { n: queryData.xKeys?.length ?? 0 }) }}</span>
              <span>{{ t('drillHint') }}</span>
              <span v-if="derivedTable.rows.length">{{ t('clickRowHint') }}</span>
            </div>
          </template>
          <Transition name="explorer-reveal">
            <div v-if="queryData.status === 'needs_action'" class="reveal-block">
              <CompatAlert type="warning" :closable="false" :title="queryData.message" />
              <div class="row action-chips">
                <CompatButton v-for="a in queryData.suggestedActions ?? []" :key="a.id" @click="change(a.patch)">{{ a.label }}</CompatButton>
              </div>
            </div>
          </Transition>
          <CompatAlert v-if="queryData.status === 'forbidden'" type="error" :closable="false" :title="queryData.message" />
          <CompatEmpty v-else-if="queryData.status === 'empty'" :description="queryData.message || t('noChart')" />
          <div class="row footer">
            <span v-if="coverage">{{ coverage }}</span>
            <span v-if="scopeText(queryData.costScope)">{{ scopeText(queryData.costScope) }}</span>
          </div>
          <Transition name="explorer-reveal">
            <div v-if="showTable && derivedTable.rows.length" ref="tableEl" class="table-wrap data-table">
              <CompatTable :data="derivedTable.rows" stripe size="small" @row-click="onTableRowClick">
                <CompatTableColumn v-for="col in derivedTable.columns" :key="col.key" :prop="col.key" :label="col.label" min-width="120">
                  <template #default="{ row }">{{ formatExplorerCell(row[col.key]) }}</template>
                </CompatTableColumn>
              </CompatTable>
            </div>
          </Transition>
        </template>
      </div>
      <div class="ai build-step" style="--build-delay: 235ms">
        <div class="row ai-prompt-row">
          <CompatTag>{{ t('ai') }}</CompatTag>
          <CompatInput v-model="instruction" class="prompt" :disabled="editing" :placeholder="t('placeholder')"
            :aria-label="t('ai')" @keyup.enter="edit" />
          <CompatButton type="primary" :loading="editing" :disabled="loading || !instruction.trim()" @click="edit">{{ t('apply') }}</CompatButton>
        </div>
        <div class="row">
          <CompatButton v-for="example in examples" :key="example" :disabled="editing" size="small" round
            @click="instruction = example">{{ example }}</CompatButton>
        </div>
        <Transition name="explorer-reveal">
          <div v-if="banner" class="row banner-row" :class="{ 'typing-banner': typingBanner }" role="status">
            <CompatAlert :type="unsupported ? 'warning' : 'success'" :title="displayedBanner || banner" :closable="false" />
            <CompatButton v-if="!unsupported" @click="undo">↶ {{ t('undo') }}</CompatButton>
          </div>
        </Transition>
      </div>
    </template>
    <CompatDrawer v-model="drawer" :append-to-body="!isFullscreen" :title="bucket" size="min(760px, 100vw)">
      <CompatAlert v-if="detailError" type="error" :title="detailError" :closable="false" />
      <template v-else-if="detail">
        <p>{{ t('total', { n: detail.totalCount }) }}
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
.explorer, .ai { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
.explorer {
  padding: 20px;
  min-width: 0;
  border: 1px solid var(--el-border-color-lighter, #edf2f7);
  border-radius: 10px;
  background: var(--el-bg-color, #fff);
  overflow-wrap: anywhere;
}
.explorer--fullscreen {
  position: fixed;
  inset: 16px;
  z-index: 2100;
  overflow: auto;
  overscroll-behavior: contain;
  align-content: start;
  grid-auto-rows: max-content;
  background: #fff;
  box-shadow: 0 24px 64px rgba(15, 23, 42, .24);
  border-radius: 12px;
}
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; }
.row :deep(button) { max-width: 100%; white-space: normal; }
.explorer--fullscreen .toolbar {
  position: sticky;
  top: 0;
  z-index: 5;
  background: #fff;
  box-shadow: 0 -12px 0 8px #fff, 0 0 0 8px #fff;
}
.actions { margin-inline-start: auto; }
.presets :deep(button[aria-pressed="true"]) { background: #e8f2ff; color: #155794; font-weight: 600; }
.control-panel { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px 16px; }
.band + .band { margin-top: 12px; padding-top: 12px; border-top: 1px solid #e2e8f0; }
.band h3 { margin: 0 0 8px; font-size: 13px; font-weight: 600; color: #1e3a5f; }
.controls { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(148px, 100%), 1fr)); gap: 12px; }
.controls label {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: end;
  gap: 4px;
  min-width: 0;
  font-size: 13px;
  color: #475569;
  border-radius: 6px;
}
/* CompatSelect renders its clear button as a sibling of the trigger. */
.controls label > :deep(.inline-flex) {
  position: relative;
  min-width: 0;
  width: 100%;
  flex-wrap: nowrap;
  overflow: hidden;
  padding: 1px;
}
.controls :deep(button[aria-haspopup]) { min-width: 0; flex: 1; overflow: hidden; }
.controls :deep(button[aria-haspopup] > span:not([data-slot="trailing"])) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.controls :deep(button[aria-haspopup]:has(~ button)) { padding-inline-end: 58px; }
.controls :deep(button[aria-haspopup] ~ button) {
  position: absolute;
  inset-inline-end: 30px;
  padding: 4px;
}
.controls .costed { display: flex; align-items: center; gap: 8px; min-height: 36px; }
.chart-stage { position: relative; display: grid; gap: 12px; min-width: 0; }
.reveal-block { display: grid; gap: 10px; }
.action-chips { margin-top: 2px; }
.chart, .chart-skeleton { height: clamp(380px, 50vh, 560px); width: 100%; }
.explorer--fullscreen .chart, .explorer--fullscreen .chart-skeleton { height: calc(100vh - 300px); min-height: 420px; }
.chart-skeleton {
  display: grid;
  align-items: end;
  padding: 28px 32px;
  border-radius: 10px;
  background: #f8fafc;
  border: 1px dashed #e2e8f0;
  overflow: hidden;
  position: relative;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
}
.skeleton-bars { display: flex; align-items: flex-end; gap: 18px; height: 72%; width: 100%; max-width: 720px; margin: 0 auto; }
.skeleton-bar {
  flex: 1;
  border-radius: 6px 6px 0 0;
  background: linear-gradient(90deg, #e2e8f0 25%, #f1f5f9 50%, #e2e8f0 75%);
  background-size: 200% 100%;
  height: calc(32% + (var(--bar-idx) % 3) * 22%);
}
.draft-progress {
  position: absolute;
  inset-inline: 0;
  top: 0;
  height: 3px;
  border-radius: 999px;
  overflow: hidden;
  background: #dbeafe;
  z-index: 4;
}
.draft-progress::after {
  content: '';
  display: block;
  width: 38%;
  height: 100%;
  background: linear-gradient(90deg, #2563eb, #38bdf8);
  border-radius: 999px;
}
.banner-row { align-items: stretch; }
.banner-row :deep([role="alert"]), .banner-row > :first-child { flex: 1 1 280px; }
.meta, .footer { color: #64748b; font-size: 13px; font-variant-numeric: tabular-nums; }
.meta { margin-top: -4px; }
.meta span + span::before { content: '·'; margin-inline-end: 8px; }
.footer:empty { display: none; }
.table-wrap { overflow: auto; max-height: 55vh; font-variant-numeric: tabular-nums; }
.data-table :deep(tbody tr) { cursor: pointer; }
.ai { background: #f4f8fd; border: 1px solid #dbeafe; border-radius: 10px; padding: 14px 16px; gap: 12px; }
.prompt { flex: 1 1 220px; }
@media (min-width: 769px) {
  .explorer:not(.explorer--fullscreen) { padding-bottom: 76px; }
  .explorer:not(.explorer--fullscreen) .ai-prompt-row { padding-right: 92px; }
}
.pulse { outline: 2px solid #1b65a8; outline-offset: 3px; }
@media (prefers-reduced-motion: no-preference) {
  .build-step {
    animation: explorerBuildIn 420ms cubic-bezier(0.22, 1, 0.36, 1) both;
    animation-delay: var(--build-delay, 0ms);
  }
  @keyframes explorerBuildIn {
    from { opacity: 0; transform: translateY(10px); }
    to { opacity: 1; transform: translateY(0); }
  }
  .explorer--fullscreen { animation: explorerZoomIn 220ms cubic-bezier(0.22, 1, 0.36, 1) both; }
  @keyframes explorerZoomIn {
    from { opacity: 0; transform: scale(0.985); }
    to { opacity: 1; transform: scale(1); }
  }
  .skeleton-bar { animation: skeletonShimmer 1.4s ease-in-out infinite, skeletonRise 600ms cubic-bezier(0.22, 1, 0.36, 1) both; animation-delay: calc(var(--bar-idx) * 80ms); }
  @keyframes skeletonShimmer {
    0% { background-position: 200% 0; }
    100% { background-position: -200% 0; }
  }
  @keyframes skeletonRise {
    from { transform: scaleY(0.18); transform-origin: bottom; opacity: 0.4; }
    to { transform: scaleY(1); transform-origin: bottom; opacity: 1; }
  }
  .draft-progress::after { animation: draftSlide 1.2s ease-in-out infinite; }
  @keyframes draftSlide {
    0% { transform: translateX(-100%); }
    100% { transform: translateX(300%); }
  }
  .explorer-reveal-enter-active, .explorer-reveal-leave-active {
    transition: opacity 260ms ease, transform 260ms cubic-bezier(0.22, 1, 0.36, 1);
  }
  .explorer-reveal-enter-from, .explorer-reveal-leave-to {
    opacity: 0;
    transform: translateY(8px);
  }
  .data-table :deep(tbody tr) {
    animation: rowFadeIn 280ms ease both;
  }
  @keyframes rowFadeIn {
    from { opacity: 0; transform: translateY(4px); }
    to { opacity: 1; transform: translateY(0); }
  }
  .typing-banner :deep(.el-alert__title)::after,
  .typing-banner :deep([data-slot="title"])::after {
    content: '▍';
    margin-inline-start: 2px;
    color: #2563eb;
    animation: cursorBlink 720ms steps(2, start) infinite;
  }
  @keyframes cursorBlink { to { opacity: 0; } }
  .pulse { animation: glow 1s ease-in-out 2; }
  @keyframes glow { 50% { outline-color: rgba(27, 101, 168, .25); } }
}
@media (max-width: 600px) {
  .explorer { padding: 12px; }
  .control-panel, .ai { padding: 12px; }
  .controls { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .prompt { order: -1; flex-basis: 100%; }
  .ai :deep(button[type="button"]) { min-height: 32px; }
}
</style>
