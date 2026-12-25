<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { i18n } from '@/i18n';
import {
  buildChartCsv,
  compatibleChartTypes,
  defaultChartViewState,
  isChartStateModified,
  isTransformableBiChart,
  transformBiChartOption,
  type BiChartConfig,
  type BiChartType,
  type BiTopN,
  type ChartViewState,
} from './chartModifier';

const props = withDefaults(
  defineProps<{
    chartConfig: BiChartConfig;
    chartId?: string;
    viewState?: ChartViewState;
    compact?: boolean;
  }>(),
  {
    chartId: '',
    viewState: undefined,
    compact: false,
  },
);

const emit = defineEmits<{
  (e: 'followUp', question: string): void;
  (e: 'update:viewState', state: ChartViewState): void;
}>();

const t = (key: string): string => String(i18n.global.t(key));
const containerRef = ref<HTMLElement | null>(null);
const internalState = ref<ChartViewState>(
  props.viewState ? { ...props.viewState } : defaultChartViewState(props.chartConfig),
);

let chartInstance: {
  setOption: (opt: Record<string, unknown>, notMerge?: boolean) => void;
  resize: () => void;
  dispose: () => void;
  on?: (event: string, handler: (params: Record<string, unknown>) => void) => void;
  getDataURL?: (opts?: Record<string, unknown>) => string;
} | null = null;
let resizeObserver: ResizeObserver | null = null;
let alive = true;

const transformable = computed(() => isTransformableBiChart(props.chartConfig));
const availableTypes = computed(() => compatibleChartTypes(props.chartConfig));
const unitOptions = computed(() => props.chartConfig.biMeta?.unitOptions ?? []);
const summaryKpis = computed(() => props.chartConfig.biMeta?.summaryKpis ?? []);
const modified = computed(() => isChartStateModified(props.chartConfig, internalState.value));

const typeLabels = computed<Record<BiChartType, string>>(() => ({
  bar: t('common.biChart.typeBar'),
  horizontalBar: t('common.biChart.typeHorizontalBar'),
  line: t('common.biChart.typeLine'),
  pie: t('common.biChart.typePie'),
}));

const topNOptions = computed<Array<{ value: BiTopN; label: string }>>(() => [
  { value: 'all', label: t('common.biChart.all') },
  { value: 3, label: 'Top3' },
  { value: 5, label: 'Top5' },
  { value: 10, label: 'Top10' },
]);

const sortLabel = computed(() => {
  if (internalState.value.sortMode === 'desc') return t('common.biChart.sortDesc');
  if (internalState.value.sortMode === 'asc') return t('common.biChart.sortAsc');
  return t('common.biChart.sortDefault');
});

const sourceLine = computed(() => {
  const parts: string[] = [];
  if (props.chartConfig.biMeta?.period) parts.push(props.chartConfig.biMeta.period);
  if (props.chartConfig.biMeta?.source) parts.push(`${t('common.biChart.sourcePrefix')}${props.chartConfig.biMeta.source}`);
  return parts.join(' · ');
});

const drillHint = computed(() => {
  const sel = internalState.value.selectedCategory;
  if (!sel) return '';
  return sel;
});

function updateState(patch: Partial<ChartViewState>): void {
  const next: ChartViewState = { ...internalState.value, ...patch };
  internalState.value = next;
  emit('update:viewState', next);
}

function setType(type: BiChartType): void {
  updateState({ chartType: type });
}

function cycleSort(): void {
  const cur = internalState.value.sortMode;
  const next = cur === 'default' ? 'desc' : cur === 'desc' ? 'asc' : 'default';
  updateState({ sortMode: next });
}

function setTopN(value: BiTopN): void {
  updateState({ topN: value });
}

function setUnit(unit: string): void {
  updateState({ activeUnit: unit, selectedCategory: undefined });
}

function toggleLabels(): void {
  updateState({ showLabels: !internalState.value.showLabels });
}

function toggleAvgLine(): void {
  updateState({ showAvgLine: !internalState.value.showAvgLine });
}

function resetView(): void {
  const def = defaultChartViewState(props.chartConfig);
  internalState.value = def;
  emit('update:viewState', def);
}

function clearSelection(): void {
  updateState({ selectedCategory: undefined });
}

function triggerDrill(mode: 'detail' | 'reason'): void {
  const name = internalState.value.selectedCategory;
  if (!name) return;
  if (mode === 'detail') {
    const tpl = props.chartConfig.biMeta?.drillPromptTemplate;
    const question = tpl && tpl.includes('{name}')
      ? tpl.replace(/\{name\}/g, name)
      : `查看「${name}」的明细数据`;
    emit('followUp', question);
  } else {
    emit('followUp', `分析「${name}」波动或异常的原因，并给出处理建议`);
  }
}

function downloadBlob(content: string, filename: string, mime: string): void {
  try {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  } catch {
    // Graceful no-op in restricted test environments.
  }
}

function exportCsv(): void {
  const csv = buildChartCsv(props.chartConfig, internalState.value);
  const title = (props.chartConfig.title || 'bi-chart').replace(/[^\w\u4e00-\u9fa5-]+/g, '_');
  downloadBlob(csv, `${title}.csv`, 'text/csv;charset=utf-8;');
}

function exportPng(): void {
  if (!chartInstance || typeof chartInstance.getDataURL !== 'function') return;
  try {
    const dataUrl = chartInstance.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: '#ffffff' });
    if (!dataUrl) return;
    const title = (props.chartConfig.title || 'bi-chart').replace(/[^\w\u4e00-\u9fa5-]+/g, '_');
    const a = document.createElement('a');
    a.href = dataUrl;
    a.download = `${title}.png`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  } catch {
    // Graceful no-op if canvas is tainted or unavailable.
  }
}

async function renderChart(): Promise<void> {
  await nextTick();
  if (!alive || !containerRef.value) return;
  try {
    const option = transformBiChartOption(props.chartConfig, internalState.value, t('common.biChart.avgPrefix'));
    if (!chartInstance) {
      const { default: echarts } = await import('@/utils/echarts');
      if (!alive || !containerRef.value) return;
      chartInstance = echarts.init(containerRef.value) as typeof chartInstance;
      if (chartInstance && typeof chartInstance.on === 'function') {
        chartInstance.on('click', (params: Record<string, unknown>) => {
          const name = typeof params?.name === 'string' ? params.name.trim() : '';
          if (!name) return;
          updateState({
            selectedCategory: internalState.value.selectedCategory === name ? undefined : name,
          });
        });
      }
    }
    chartInstance?.setOption(option, true);
  } catch {
    // Graceful no-op in headless/jsdom environments where canvas is unavailable.
  }
}

watch(
  () => props.viewState,
  (val) => {
    if (!val) return;
    internalState.value = { ...val };
  },
  { deep: true },
);

watch(
  () => props.chartConfig,
  (cfg) => {
    internalState.value = props.viewState ? { ...props.viewState } : defaultChartViewState(cfg);
    void renderChart();
  },
);

watch(
  internalState,
  () => {
    void renderChart();
  },
  { deep: true },
);

onMounted(() => {
  void renderChart();
  if (typeof ResizeObserver !== 'undefined' && containerRef.value) {
    resizeObserver = new ResizeObserver(() => {
      try { chartInstance?.resize(); } catch { /* noop */ }
    });
    resizeObserver.observe(containerRef.value);
  }
});

onBeforeUnmount(() => {
  alive = false;
  resizeObserver?.disconnect();
  resizeObserver = null;
  try { chartInstance?.dispose(); } catch { /* noop */ }
  chartInstance = null;
});
</script>

<template>
  <div
    class="interactive-bi-chart"
    :class="{ 'is-compact': compact }"
    data-testid="interactive-bi-chart"
  >
    <!-- Executive KPI strip linked directly to chart data -->
    <div
      v-if="summaryKpis.length"
      class="bi-kpi-strip"
      data-testid="bi-chart-kpis"
    >
      <div
        v-for="(kpi, idx) in summaryKpis"
        :key="`${kpi.label}-${idx}`"
        class="bi-kpi-item"
        :class="`tone-${kpi.tone || 'neutral'}`"
      >
        <span class="bi-kpi-label">{{ kpi.label }}</span>
        <strong class="bi-kpi-value">{{ kpi.value }}</strong>
      </div>
    </div>

    <!-- Interactive BI toolbar -->
    <div
      v-if="transformable"
      class="bi-toolbar"
      data-testid="bi-chart-toolbar"
    >
      <div class="bi-toolbar-group" role="group" :aria-label="t('common.biChart.chartType')">
        <button
          v-for="tType in availableTypes"
          :key="tType"
          type="button"
          class="bi-btn"
          :class="{ 'is-active': internalState.chartType === tType }"
          :data-testid="`bi-type-${tType}`"
          @click="setType(tType)"
        >
          {{ typeLabels[tType] }}
        </button>
      </div>

      <div class="bi-toolbar-group">
        <button
          type="button"
          class="bi-btn"
          :class="{ 'is-active': internalState.sortMode !== 'default' }"
          data-testid="bi-sort-btn"
          @click="cycleSort"
        >
          {{ sortLabel }}
        </button>

        <template v-if="!compact">
          <button
            v-for="opt in topNOptions"
            :key="String(opt.value)"
            type="button"
            class="bi-btn"
            :class="{ 'is-active': internalState.topN === opt.value }"
            :data-testid="`bi-topn-${opt.value}`"
            @click="setTopN(opt.value)"
          >
            {{ opt.label }}
          </button>
        </template>
      </div>

      <div v-if="unitOptions.length >= 2" class="bi-toolbar-group" role="group" :aria-label="t('common.biChart.unit')">
        <button
          v-for="u in unitOptions"
          :key="u.unit"
          type="button"
          class="bi-btn is-unit"
          :class="{ 'is-active': internalState.activeUnit === u.unit }"
          :data-testid="`bi-unit-${u.unit}`"
          @click="setUnit(u.unit)"
        >
          {{ u.unit }}
        </button>
      </div>

      <div v-if="!compact" class="bi-toolbar-group">
        <button
          type="button"
          class="bi-btn"
          :class="{ 'is-active': internalState.showLabels }"
          data-testid="bi-labels-toggle"
          @click="toggleLabels"
        >
          {{ t('common.biChart.labels') }}
        </button>
        <button
          v-if="internalState.chartType !== 'pie'"
          type="button"
          class="bi-btn"
          :class="{ 'is-active': internalState.showAvgLine }"
          data-testid="bi-avg-toggle"
          @click="toggleAvgLine"
        >
          {{ t('common.biChart.avgLine') }}
        </button>
        <button
          v-if="modified"
          type="button"
          class="bi-btn is-reset"
          data-testid="bi-reset-btn"
          @click="resetView"
        >
          {{ t('common.biChart.reset') }}
        </button>
      </div>

      <div class="bi-toolbar-group bi-toolbar-export">
        <button
          v-if="modified && compact"
          type="button"
          class="bi-btn is-reset"
          data-testid="bi-reset-btn"
          @click="resetView"
        >
          {{ t('common.biChart.reset') }}
        </button>
        <button
          type="button"
          class="bi-btn"
          data-testid="bi-export-csv"
          @click="exportCsv"
        >
          CSV
        </button>
        <button
          type="button"
          class="bi-btn"
          data-testid="bi-export-png"
          @click="exportPng"
        >
          PNG
        </button>
      </div>
    </div>

    <!-- ECharts canvas -->
    <div
      :id="chartId || undefined"
      ref="containerRef"
      class="bi-chart-canvas"
      :class="{ 'is-compact': compact }"
    />

    <!-- Click-to-drill-down context bar -->
    <div
      v-if="drillHint"
      class="bi-drill-bar"
      data-testid="bi-chart-drill-bar"
    >
      <span class="bi-drill-label">
        {{ t('common.biChart.selected') }}<strong>{{ drillHint }}</strong>
      </span>
      <div class="bi-drill-actions">
        <button
          type="button"
          class="bi-drill-btn is-primary"
          data-testid="bi-drill-detail"
          @click="triggerDrill('detail')"
        >
          {{ t('common.biChart.drillDetail') }}
        </button>
        <button
          type="button"
          class="bi-drill-btn"
          data-testid="bi-drill-reason"
          @click="triggerDrill('reason')"
        >
          {{ t('common.biChart.drillReason') }}
        </button>
        <button
          type="button"
          class="bi-drill-btn is-ghost"
          data-testid="bi-drill-cancel"
          @click="clearSelection"
        >
          {{ t('common.biChart.cancel') }}
        </button>
      </div>
    </div>

    <!-- Source & period footer -->
    <div v-if="sourceLine" class="bi-source-footer">
      <span>{{ sourceLine }}</span>
      <span v-if="transformable" class="bi-tip">{{ t('common.biChart.tip') }}</span>
    </div>
  </div>
</template>

<style scoped>
.interactive-bi-chart {
  border: 1px solid var(--cs-border, #dce3ec);
  border-radius: 12px;
  background: var(--cs-surface, #ffffff);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.interactive-bi-chart.is-compact {
  padding: 8px 10px;
  gap: 6px;
}

.bi-kpi-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.bi-kpi-item {
  flex: 1 1 110px;
  min-width: 96px;
  padding: 7px 10px;
  border-radius: 8px;
  background: var(--cs-surface-subtle, #f8fafc);
  border: 1px solid var(--cs-border, #e2e8f0);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.bi-kpi-label {
  font-size: 11px;
  color: #64748b;
  line-height: 1.2;
}

.bi-kpi-value {
  font-size: 14px;
  font-weight: 600;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}

.bi-kpi-item.tone-good {
  background: #f0fdf4;
  border-color: #bbf7d0;
}
.bi-kpi-item.tone-good .bi-kpi-value {
  color: #047857;
}

.bi-kpi-item.tone-warn {
  background: #fffbeb;
  border-color: #fde68a;
}
.bi-kpi-item.tone-warn .bi-kpi-value {
  color: #b45309;
}

.bi-kpi-item.tone-danger {
  background: #fef2f2;
  border-color: #fecaca;
}
.bi-kpi-item.tone-danger .bi-kpi-value {
  color: #b91c1c;
}

.bi-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding-bottom: 6px;
  border-bottom: 1px solid #f1f5f9;
}

.bi-toolbar-group {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.bi-toolbar-export {
  margin-left: auto;
}

.bi-btn {
  border: 0;
  background: transparent;
  color: #475569;
  font-size: 11.5px;
  line-height: 1;
  padding: 4px 8px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.14s ease, color 0.14s ease;
}

.bi-btn:hover {
  background: #e2e8f0;
  color: #0f172a;
}

.bi-btn.is-active {
  background: #2563eb;
  color: #ffffff;
  font-weight: 500;
}

.bi-btn.is-unit.is-active {
  background: #0891b2;
  color: #ffffff;
}

.bi-btn.is-reset {
  color: #dc2626;
}

.bi-chart-canvas {
  width: 100%;
  height: 300px;
}

.bi-chart-canvas.is-compact {
  height: 220px;
}

.bi-drill-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 8px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  font-size: 12px;
  color: #1e3a8a;
}

.bi-drill-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.bi-drill-btn {
  border: 1px solid #93c5fd;
  background: #ffffff;
  color: #1d4ed8;
  font-size: 11.5px;
  padding: 3px 9px;
  border-radius: 6px;
  cursor: pointer;
}

.bi-drill-btn.is-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
}

.bi-drill-btn.is-ghost {
  border-color: transparent;
  background: transparent;
  color: #475569;
}

.bi-source-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 11px;
  color: #64748b;
  padding-top: 2px;
}

.bi-tip {
  color: #94a3b8;
}
</style>
