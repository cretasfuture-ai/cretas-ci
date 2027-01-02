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
const instruction = ref('');
const editing = ref(false);
const banner = ref('');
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
  highlightedControls.value = [];
  banner.value = '';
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

async function drill(params: {
  dataIndex?: number;
  seriesIndex?: number;
  name?: string;
  seriesName?: string;
  data?: unknown;
}) {
  const data = queryData.value;
  if (data?.status !== 'ok' || !data.resolvedSpec) return;
  const xKeys = data.xKeys ?? [];
  const seriesKeys = data.seriesKeys ?? [];
  let xValue = params.dataIndex != null ? xKeys[params.dataIndex] : undefined;
  let seriesValue: string | null | undefined;
  const chart = data.resolvedSpec.chartType;
  if (chart === 'heatmap' && Array.isArray(params.data)) {
    const [xi, si] = params.data as [number, number];
    xValue = xKeys[xi];
    seriesValue = seriesKeys[si] ?? undefined;
  } else if (chart === 'scatter' && params.data && typeof params.data === 'object') {
    const point = params.data as { xValue?: string; seriesValue?: string | null };
    xValue = point.xValue ?? xValue;
    seriesValue = point.seriesValue ?? undefined;
  } else if (data.resolvedSpec.seriesBy !== 'none') {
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
      factoryId: props.factoryId, spec: data.resolvedSpec, xValue, seriesValue,
    }));
    if (id === detailRevision) detail.value = rows;
  } catch (error) {
    if (id === detailRevision) detailError.value = errorMessage(error);
  }
}

watch([chartEl, queryData], ([el, data], _, cleanup) => {
  if (!el || data?.status !== 'ok' || !data.echartsOption) return;
  const chart = echarts.init(el, 'cretas');
  chart.setOption(data.echartsOption, true);
  chart.on('click', params => { void drill(params); });
  const observer = new ResizeObserver(() => chart.resize());
  observer.observe(el);
  cleanup(() => {
    observer.disconnect();
    chart.dispose();
  });
}, { flush: 'post' });

onBeforeUnmount(() => {
  revision++;
  detailRevision++;
  clearTimeout(pulseTimer);
});
</script>

<template>
  <section class="explorer" :aria-busy="loading">
    <div v-if="failure" class="row">
      <CompatAlert type="error" :closable="false" :title="failure" />
      <CompatButton @click="spec ? runQuery(spec) : loadCatalog(retryDataset)">{{ t('retry') }}</CompatButton>
      <CompatButton v-if="!catalog && history.length" @click="undo">↶ {{ t('undo') }}</CompatButton>
    </div>
    <div v-if="!catalog && loading" role="status">{{ t('loading') }}</div>
    <template v-if="catalog && spec">
      <div class="row">
        <div v-if="catalog.datasets.length > 1" class="row" :class="{ pulse: highlightedControls.includes('dataset') }">
          <CompatButton v-for="d in catalog.datasets" :key="d.id" round
            :type="spec.dataset === d.id ? 'primary' : 'default'" :aria-pressed="spec.dataset === d.id"
            @click="switchDataset(d.id)">{{ d.label }}</CompatButton>
        </div>
        <div class="row actions">
          <CompatButton :disabled="!history.length" @click="undo">↶ {{ t('undo') }}</CompatButton>
          <CompatButton @click="replaceSpec(sanitizeSpecForCatalog(catalog.defaultSpec, catalog))">{{ t('reset') }}</CompatButton>
        </div>
      </div>
      <div v-if="catalog.presets.length" class="row">
        <CompatButton v-for="p in catalog.presets" :key="p.id" size="small" round
          @click="replaceSpec(p.spec)">{{ p.label }}</CompatButton>
      </div>
      <div class="controls">
        <label :class="{ pulse: highlightedControls.includes('x') }">{{ t('x') }}
          <CompatSelect :model-value="spec.x.dimension" @update:model-value="change({ x: { dimension: $event } })">
            <CompatOption v-for="o in catalog.dimensions" :key="o.id" :label="o.label" :value="o.id" />
          </CompatSelect>
        </label>
        <label v-if="spec.x.dimension === 'date'" :class="{ pulse: highlightedControls.includes('timeGrain') }">{{ t('timeGrain') }}
          <CompatSelect :model-value="spec.x.timeGrain" @update:model-value="change({ x: { timeGrain: $event } })">
            <CompatOption v-for="o in catalog.timeGrains" :key="o.id" :label="o.label" :value="o.id" />
          </CompatSelect>
        </label>
        <label :class="{ pulse: highlightedControls.includes('y') }">{{ t('y') }}
          <CompatSelect :model-value="metricIds" multiple collapse-tags collapse-tags-tooltip @update:model-value="changeMetrics">
            <CompatOption v-for="o in catalog.metrics" :key="o.id" :label="o.label" :value="o.id"
              :disabled="metricIds.includes(o.id) ? metricIds.length === 1 : metricIds.length >= 3" />
          </CompatSelect>
        </label>
        <label :class="{ pulse: highlightedControls.includes('seriesBy') }">{{ t('seriesBy') }}
          <CompatSelect :model-value="spec.seriesBy" @update:model-value="change({ seriesBy: $event })">
            <CompatOption v-for="o in catalog.seriesBy" :key="o.id" :label="o.label" :value="o.id" />
          </CompatSelect>
        </label>
        <label :class="{ pulse: highlightedControls.includes('chartType') }">{{ t('chartType') }}
          <CompatSelect :model-value="spec.chartType" @update:model-value="change({ chartType: $event })">
            <CompatOption v-for="o in catalog.chartTypes" :key="o.id" :label="o.label" :value="o.id" />
          </CompatSelect>
        </label>
        <label :class="{ pulse: highlightedControls.includes('unit') }">{{ t('unit') }}
          <CompatSelect :model-value="spec.filters.unit" clearable :placeholder="t('all')"
            @update:model-value="change({ filters: { unit: $event ?? null } })">
            <CompatOption v-for="o in catalog.units" :key="o.unit" :label="(o.unit || t('unknownUnit')) + ' (' + o.rowCount + ')'" :value="o.unit" />
          </CompatSelect>
        </label>
        <label v-if="catalog.products.length" :class="{ pulse: highlightedControls.includes('productTypeIds') }">{{ t('products') }}
          <CompatSelect :model-value="spec.filters.productTypeIds ?? []" multiple filterable collapse-tags clearable
            :placeholder="t('all')" @update:model-value="change({ filters: { productTypeIds: $event } })">
            <CompatOption v-for="o in catalog.products" :key="o.code" :label="o.name" :value="o.code" />
          </CompatSelect>
        </label>
        <label v-if="catalog.processes.length" :class="{ pulse: highlightedControls.includes('processNames') }">{{ t('processes') }}
          <CompatSelect :model-value="spec.filters.processNames ?? []" multiple filterable collapse-tags clearable
            :placeholder="t('all')" @update:model-value="change({ filters: { processNames: $event } })">
            <CompatOption v-for="name in catalog.processes" :key="name" :label="name" :value="name" />
          </CompatSelect>
        </label>
        <label :class="{ pulse: highlightedControls.includes('sort') }">{{ t('sort') }}
          <CompatSelect :model-value="(spec.sort.by === 'x' ? 'x' : 'metric') + '-' + spec.sort.order"
            @update:model-value="change({ sort: { by: $event.startsWith('x-') ? 'x' : 'y', order: $event.endsWith('asc') ? 'asc' : 'desc' } })">
            <CompatOption v-for="key in ['x-asc', 'x-desc', 'metric-desc', 'metric-asc']" :key="key" :value="key" :label="t(key)" />
          </CompatSelect>
        </label>
        <label :class="{ pulse: highlightedControls.includes('topN') }">{{ t('topN') }}
          <CompatSelect :model-value="spec.topN ?? 0" @update:model-value="change({ topN: $event || null })">
            <CompatOption v-for="n in [5, 10, 15, 20, 0]" :key="n" :value="n" :label="n ? String(n) : t('all')" />
          </CompatSelect>
        </label>
        <label v-if="kind === 'cost'" class="costed" :class="{ pulse: highlightedControls.includes('onlyCosted') }">
          <input type="checkbox" :checked="spec.filters.onlyCosted" @change="change({ filters: { onlyCosted: !spec.filters.onlyCosted } })">
          {{ t('onlyCosted') }}
        </label>
      </div>
      <div v-if="loading" class="loading" role="status">{{ t('loading') }}</div>
      <template v-else-if="queryData">
        <template v-if="queryData.status === 'ok' && queryData.echartsOption">
          <div ref="chartEl" class="chart" />
          <small>{{ t('drillHint') }}</small>
        </template>
        <template v-else-if="queryData.status === 'needs_action'">
          <CompatAlert type="warning" :closable="false" :title="queryData.message" />
          <div class="row">
            <CompatButton v-for="a in queryData.suggestedActions ?? []" :key="a.id" @click="change(a.patch)">{{ a.label }}</CompatButton>
          </div>
        </template>
        <CompatAlert v-else-if="queryData.status === 'forbidden'" type="error" :closable="false" :title="queryData.message" />
        <CompatEmpty v-else :description="queryData.message || t('noChart')" />
        <div class="row footer">
          <span v-if="coverage">{{ coverage }}</span>
          <span v-if="scopeText(queryData.costScope)">{{ scopeText(queryData.costScope) }}</span>
          <CompatButton v-if="queryData.status === 'ok' && queryData.columns?.length" class="actions" size="small"
            :aria-expanded="showTable" @click="showTable = !showTable">{{ t(showTable ? 'hideTable' : 'showTable') }}</CompatButton>
        </div>
        <div v-if="showTable && queryData.status === 'ok' && queryData.columns?.length" class="table-wrap">
          <CompatTable :data="queryData.rows ?? []" stripe size="small">
            <CompatTableColumn v-for="col in queryData.columns" :key="col.key" :prop="col.key" :label="col.label" min-width="120" />
          </CompatTable>
        </div>
      </template>
      <div class="ai">
        <div class="row">
          <CompatTag>{{ t('ai') }}</CompatTag>
          <CompatInput v-model="instruction" class="prompt" :disabled="editing" :placeholder="t('placeholder')"
            :aria-label="t('ai')" @keyup.enter="edit" />
          <CompatButton type="primary" :loading="editing" :disabled="loading || !instruction.trim()" @click="edit">{{ t('apply') }}</CompatButton>
        </div>
        <div class="row">
          <CompatButton v-for="example in examples" :key="example" :disabled="editing" size="small" round
            @click="instruction = example">{{ example }}</CompatButton>
        </div>
        <div v-if="banner" class="row" role="status">
          <CompatAlert :type="unsupported ? 'warning' : 'success'" :title="banner" :closable="false" />
          <CompatButton v-if="!unsupported" @click="undo">↶ {{ t('undo') }}</CompatButton>
        </div>
      </div>
    </template>
    <CompatDrawer v-model="drawer" :title="bucket" size="min(760px, 100vw)">
      <CompatAlert v-if="detailError" type="error" :title="detailError" :closable="false" />
      <template v-else-if="detail">
        <p>{{ t('total', { n: detail.totalCount }) }}
          <CompatTag v-if="detail.truncated" type="warning">{{ t('truncated', { n: detail.rows.length }) }}</CompatTag>
        </p>
        <CompatAlert v-if="scopeText(detail.costScope)" type="warning" :title="scopeText(detail.costScope)" :closable="false" />
        <div class="table-wrap">
          <CompatTable :data="detail.rows" stripe size="small">
            <CompatTableColumn v-for="col in detail.columns" :key="col.key" :prop="col.key" :label="col.label" min-width="128" />
          </CompatTable>
        </div>
      </template>
      <span v-else>{{ t('loading') }}</span>
    </CompatDrawer>
  </section>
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
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; }
.row :deep(button) { max-width: 100%; white-space: normal; }
.actions { margin-inline-start: auto; }
.controls { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(156px, 100%), 1fr)); gap: 12px; }
.controls label { display: grid; gap: 4px; min-width: 0; font-size: 13px; border-radius: 6px; align-content: end; }
.controls :deep(button[aria-haspopup]) { min-width: 0; flex: 1; overflow: hidden; }
.controls :deep(button[aria-haspopup] span:not([class*="icon"])) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.controls .costed { display: flex; align-items: center; gap: 8px; }
.chart, .loading { height: clamp(300px, 42vh, 460px); width: 100%; }
.loading { display: grid; place-items: center; }
small, .footer { color: var(--el-text-color-secondary, #64748b); font-size: 13px; }
.table-wrap { overflow-x: auto; max-height: 55vh; }
.ai { border-top: 1px solid var(--el-border-color-lighter, #edf2f7); padding-top: 16px; gap: 12px; }
.prompt { flex: 1 1 220px; }
.pulse { outline: 2px solid #1b65a8; outline-offset: 3px; }
@media (prefers-reduced-motion: no-preference) {
  .pulse { animation: glow 1s ease-in-out 2; }
  @keyframes glow { 50% { outline-color: rgba(27, 101, 168, .25); } }
}
@media (max-width: 600px) {
  .explorer { padding: 12px; }
  .controls { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .prompt { order: -1; flex-basis: 100%; }
  .ai :deep(button[type="button"]) { min-height: 32px; }
}
</style>
