/**
 * Interactive BI chart state, option transformations, CSV export, and
 * conversational visual follow-up parser.
 *
 * Pure client-side transformations operate strictly on the grounded chart
 * data already returned by the backend — zero hallucinated numbers, never sums
 * across different units.
 */

export type BiChartType = 'bar' | 'horizontalBar' | 'line' | 'pie';
export type BiSortMode = 'default' | 'desc' | 'asc';
export type BiTopN = 'all' | 3 | 5 | 10;

export interface BiKpiItem {
  label: string;
  value: string;
  tone?: 'neutral' | 'good' | 'warn' | 'danger';
}

export interface BiUnitSeries {
  name: string;
  data: number[];
  color?: string;
}

export interface BiUnitOption {
  unit: string;
  title?: string;
  categories: string[];
  series: BiUnitSeries[];
}

export interface BiChartMeta {
  metric?: string;
  dimension?: string;
  unit?: string;
  period?: string;
  source?: string;
  summaryKpis?: BiKpiItem[];
  drillPromptTemplate?: string;
  canSwitchTypes?: BiChartType[];
  unitOptions?: BiUnitOption[];
}

export interface BiChartConfig {
  type?: string;
  title?: string;
  template_scope?: { dimension: string; measure: string };
  biMeta?: BiChartMeta;
  option: Record<string, unknown>;
}

export interface ChartViewState {
  chartType: BiChartType;
  sortMode: BiSortMode;
  topN: BiTopN;
  showLabels: boolean;
  showAvgLine: boolean;
  activeUnit?: string;
  selectedCategory?: string;
}

export interface ChartFollowUpPatch {
  patch: Partial<ChartViewState>;
  summary: string;
}

const DEFAULT_PALETTE = ['#2563eb', '#059669', '#d97706', '#dc2626', '#475569', '#0891b2'];

function deepClone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function asRecord(v: unknown): Record<string, unknown> | null {
  return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}

function numericValue(item: unknown): number {
  if (typeof item === 'number' && Number.isFinite(item)) return item;
  if (item && typeof item === 'object' && 'value' in item) {
    const v = Number((item as { value?: unknown }).value);
    return Number.isFinite(v) ? v : 0;
  }
  const n = Number(item);
  return Number.isFinite(n) ? n : 0;
}

function normalizeRawType(raw?: string): BiChartType {
  const t = String(raw || '').toLowerCase();
  if (t === 'pie') return 'pie';
  if (t === 'line' || t === 'area') return 'line';
  if (t === 'horizontalbar' || t === 'bar_horizontal') return 'horizontalBar';
  return 'bar';
}

function detectInitialType(cfg: BiChartConfig): BiChartType {
  const opt = asRecord(cfg.option);
  const series = Array.isArray(opt?.series) ? (opt.series as Array<Record<string, unknown>>) : [];
  const firstType = typeof series[0]?.type === 'string' ? series[0].type : undefined;
  if (firstType === 'pie') return 'pie';
  if (firstType === 'line') return 'line';
  const yAxis = asRecord(Array.isArray(opt?.yAxis) ? opt.yAxis[0] : opt?.yAxis);
  const xAxis = asRecord(Array.isArray(opt?.xAxis) ? opt.xAxis[0] : opt?.xAxis);
  if (yAxis?.type === 'category' && xAxis?.type === 'value') return 'horizontalBar';
  return normalizeRawType(cfg.type);
}

interface ExtractedDataset {
  categories: string[];
  series: Array<{
    name: string;
    values: number[];
    color?: string;
    stack?: string;
  }>;
  yName: string;
  title: string;
  subtext: string;
  unit: string;
  isPieSource: boolean;
}

function extractDataset(cfg: BiChartConfig, activeUnit?: string): ExtractedDataset {
  const opt = asRecord(cfg.option) ?? {};
  const titleObj = asRecord(opt.title);
  const baseTitle = (typeof titleObj?.text === 'string' ? titleObj.text : undefined) || cfg.title || '';
  const subtext = typeof titleObj?.subtext === 'string' ? titleObj.subtext : '';
  const meta = cfg.biMeta;

  if (activeUnit && Array.isArray(meta?.unitOptions)) {
    const matched = meta.unitOptions.find((u) => u.unit === activeUnit);
    if (matched && Array.isArray(matched.categories) && Array.isArray(matched.series) && matched.series.length > 0) {
      return {
        categories: matched.categories.map((c) => String(c)),
        series: matched.series.map((s, idx) => ({
          name: s.name,
          values: s.data.map((d) => numericValue(d)),
          color: s.color || DEFAULT_PALETTE[idx % DEFAULT_PALETTE.length],
        })),
        yName: matched.unit,
        title: matched.title || baseTitle,
        subtext,
        unit: matched.unit,
        isPieSource: false,
      };
    }
  }

  const seriesArr = Array.isArray(opt.series) ? (opt.series as Array<Record<string, unknown>>) : [];
  const firstSeries = seriesArr[0];
  const isPieSource = firstSeries?.type === 'pie';

  if (isPieSource) {
    const rawData = Array.isArray(firstSeries.data) ? firstSeries.data : [];
    const categories: string[] = [];
    const values: number[] = [];
    for (const item of rawData) {
      const rec = asRecord(item);
      categories.push(String(rec?.name ?? ''));
      values.push(numericValue(rec?.value ?? item));
    }
    return {
      categories,
      series: [{
        name: typeof firstSeries.name === 'string' && firstSeries.name ? firstSeries.name : baseTitle || '数值',
        values,
        color: DEFAULT_PALETTE[0],
      }],
      yName: meta?.unit || '',
      title: baseTitle,
      subtext,
      unit: meta?.unit || '',
      isPieSource: true,
    };
  }

  const xAxisObj = asRecord(Array.isArray(opt.xAxis) ? opt.xAxis[0] : opt.xAxis);
  const yAxisObj = asRecord(Array.isArray(opt.yAxis) ? opt.yAxis[0] : opt.yAxis);
  const isHorizontal = yAxisObj?.type === 'category' && xAxisObj?.type === 'value';
  const catAxis = isHorizontal ? yAxisObj : xAxisObj;
  const valAxis = isHorizontal ? xAxisObj : yAxisObj;

  const categories = Array.isArray(catAxis?.data) ? catAxis.data.map((c) => String(c)) : [];
  const yName = (typeof valAxis?.name === 'string' ? valAxis.name : '') || meta?.unit || '';

  const series = seriesArr.map((s, idx) => {
    const itemStyle = asRecord(s.itemStyle);
    const rawColor = typeof itemStyle?.color === 'string' ? itemStyle.color : undefined;
    const rawData = Array.isArray(s.data) ? s.data : [];
    return {
      name: typeof s.name === 'string' && s.name ? s.name : `系列${idx + 1}`,
      values: rawData.map((d) => numericValue(d)),
      color: rawColor || DEFAULT_PALETTE[idx % DEFAULT_PALETTE.length],
      stack: typeof s.stack === 'string' ? s.stack : undefined,
    };
  });

  return {
    categories,
    series,
    yName,
    title: baseTitle,
    subtext,
    unit: meta?.unit || yName,
    isPieSource: false,
  };
}

function hasAvgMarkLine(cfg: BiChartConfig): boolean {
  const opt = asRecord(cfg.option);
  const series = Array.isArray(opt?.series) ? (opt.series as Array<Record<string, unknown>>) : [];
  const ml = asRecord(series[0]?.markLine);
  const data = Array.isArray(ml?.data) ? ml.data : [];
  return data.some((d) => asRecord(d)?.type === 'average');
}

function hasVisibleLabels(cfg: BiChartConfig): boolean {
  const opt = asRecord(cfg.option);
  const series = Array.isArray(opt?.series) ? (opt.series as Array<Record<string, unknown>>) : [];
  const lbl = asRecord(series[0]?.label);
  return lbl?.show === true;
}

export function defaultChartViewState(cfg: BiChartConfig): ChartViewState {
  const unitOptions = cfg.biMeta?.unitOptions;
  return {
    chartType: detectInitialType(cfg),
    sortMode: 'default',
    topN: 'all',
    showLabels: hasVisibleLabels(cfg),
    showAvgLine: hasAvgMarkLine(cfg),
    activeUnit: cfg.biMeta?.unit || (Array.isArray(unitOptions) && unitOptions[0]?.unit ? unitOptions[0].unit : undefined),
    selectedCategory: undefined,
  };
}

export function compatibleChartTypes(cfg: BiChartConfig): BiChartType[] {
  const ds = extractDataset(cfg);
  const explicit = cfg.biMeta?.canSwitchTypes;
  const allowPie = ds.series.length === 1 && ds.series[0].values.every((v) => v >= 0);

  if (Array.isArray(explicit) && explicit.length > 0) {
    const filtered = explicit.filter((t): t is BiChartType => {
      if (t === 'pie' && !allowPie) return false;
      return t === 'bar' || t === 'horizontalBar' || t === 'line' || t === 'pie';
    });
    if (filtered.length > 0) return filtered;
  }

  const base: BiChartType[] = ['bar', 'horizontalBar', 'line'];
  if (allowPie && ds.categories.length <= 12) {
    base.push('pie');
  }
  return base;
}

function applySortAndTopN(ds: ExtractedDataset, sortMode: BiSortMode, topN: BiTopN): ExtractedDataset {
  const count = ds.categories.length;
  if (count === 0 || ds.series.length === 0) return ds;

  let indices = Array.from({ length: count }, (_, i) => i);
  if (sortMode !== 'default') {
    const hasStack = ds.series.some((s) => Boolean(s.stack));
    const score = (idx: number): number => {
      if (hasStack) {
        return ds.series.reduce((acc, s) => acc + (s.values[idx] ?? 0), 0);
      }
      return ds.series[0].values[idx] ?? 0;
    };
    indices.sort((a, b) => (sortMode === 'desc' ? score(b) - score(a) : score(a) - score(b)));
  }

  if (topN !== 'all' && indices.length > topN) {
    indices = indices.slice(0, topN);
  }

  return {
    ...ds,
    categories: indices.map((i) => ds.categories[i]),
    series: ds.series.map((s) => ({
      ...s,
      values: indices.map((i) => s.values[i] ?? 0),
    })),
  };
}

export function isChartStateModified(cfg: BiChartConfig, state: ChartViewState): boolean {
  const def = defaultChartViewState(cfg);
  return (
    state.chartType !== def.chartType ||
    state.sortMode !== def.sortMode ||
    state.topN !== def.topN ||
    state.showLabels !== def.showLabels ||
    state.showAvgLine !== def.showAvgLine ||
    (state.activeUnit || '') !== (def.activeUnit || '') ||
    Boolean(state.selectedCategory)
  );
}

/**
 * Determine whether the chart option has a standard category/value or pie
 * layout that can be safely transformed without altering exotic ECharts specs.
 */
export function isTransformableBiChart(cfg: BiChartConfig): boolean {
  const opt = asRecord(cfg.option);
  const series = Array.isArray(opt?.series) ? (opt.series as Array<Record<string, unknown>>) : [];
  if (series.length === 0) return false;
  const t = String(series[0]?.type || '');
  if (t === 'pie') return true;
  if (t === 'bar' || t === 'line') {
    const xAxis = asRecord(Array.isArray(opt?.xAxis) ? opt.xAxis[0] : opt?.xAxis);
    const yAxis = asRecord(Array.isArray(opt?.yAxis) ? opt.yAxis[0] : opt?.yAxis);
    return (
      (xAxis?.type === 'category' && Array.isArray(xAxis?.data)) ||
      (yAxis?.type === 'category' && Array.isArray(yAxis?.data))
    );
  }
  return false;
}

export function transformBiChartOption(
  cfg: BiChartConfig,
  state: ChartViewState,
  avgPrefix = 'Avg',
): Record<string, unknown> {
  if (!isTransformableBiChart(cfg)) {
    return deepClone(cfg.option);
  }

  const rawDs = extractDataset(cfg, state.activeUnit);
  const ds = applySortAndTopN(rawDs, state.sortMode, state.topN);
  const effectiveType: BiChartType =
    state.chartType === 'pie' && !(ds.series.length === 1 && ds.series[0].values.every((v) => v >= 0))
      ? 'bar'
      : state.chartType;

  const palette = Array.isArray((cfg.option as Record<string, unknown>).color)
    ? ((cfg.option as Record<string, unknown>).color as string[])
    : DEFAULT_PALETTE;

  const titleObj: Record<string, unknown> = {
    text: ds.title,
    subtext: ds.subtext,
    left: 'left',
    itemGap: 4,
    textStyle: { fontSize: 14, fontWeight: 600, color: '#0f172a' },
    subtextStyle: { fontSize: 11.5, color: '#64748b' },
  };

  const tooltipStyle = {
    confine: true,
    backgroundColor: 'rgba(15, 23, 42, 0.92)',
    borderWidth: 0,
    textStyle: { color: '#f8fafc', fontSize: 12 },
  };

  if (effectiveType === 'pie') {
    const s = ds.series[0];
    const data = ds.categories
      .map((name, idx) => {
        const value = s.values[idx] ?? 0;
        const dimmed = Boolean(state.selectedCategory && state.selectedCategory !== name);
        return {
          name,
          value,
          itemStyle: {
            borderRadius: 4,
            borderColor: '#ffffff',
            borderWidth: 2,
            opacity: dimmed ? 0.32 : 1,
          },
        };
      })
      .filter((d) => d.value > 0);

    return {
      color: palette,
      title: titleObj,
      tooltip: {
        ...tooltipStyle,
        trigger: 'item',
        formatter: '{b}: {c} ({d}%)',
      },
      legend: { bottom: 2, textStyle: { fontSize: 12, color: '#475569' } },
      series: [{
        name: s.name,
        type: 'pie',
        radius: ['44%', '68%'],
        center: ['50%', '52%'],
        label: {
          show: state.showLabels || ds.categories.length <= 8,
          fontSize: 12,
          color: '#334155',
          formatter: '{b}\n{c} ({d}%)',
        },
        data,
      }],
    };
  }

  const single = ds.series.length === 1;
  const isHorizontal = effectiveType === 'horizontalBar';
  const showZoom = !isHorizontal && ds.categories.length > 8;
  const hasStack = ds.series.some((s) => Boolean(s.stack));

  const seriesOut = ds.series.map((s, idx) => {
    const baseColor = s.color || palette[idx % palette.length];
    const data = s.values.map((val, cIdx) => {
      const cat = ds.categories[cIdx];
      const dimmed = Boolean(state.selectedCategory && state.selectedCategory !== cat);
      if (effectiveType === 'line') {
        return { value: val, itemStyle: dimmed ? { opacity: 0.3 } : undefined };
      }
      return {
        value: val,
        itemStyle: {
          color: baseColor,
          opacity: dimmed ? 0.32 : 1,
          borderRadius: s.stack ? [0, 0, 0, 0] : isHorizontal ? [0, 4, 4, 0] : [4, 4, 0, 0],
        },
      };
    });

    const entry: Record<string, unknown> = {
      name: s.name,
      type: effectiveType === 'line' ? 'line' : 'bar',
      data,
      label: {
        show: state.showLabels && !s.stack,
        position: effectiveType === 'line' ? 'top' : isHorizontal ? 'right' : 'top',
        fontSize: 11,
        color: '#334155',
      },
    };

    if (effectiveType === 'line') {
      entry.smooth = true;
      entry.symbolSize = 7;
      entry.lineStyle = { width: 2.5, color: baseColor };
      entry.itemStyle = { color: baseColor };
      if (single) {
        entry.areaStyle = { opacity: 0.1 };
      }
    } else {
      entry.barMaxWidth = 34;
      entry.itemStyle = { color: baseColor };
      if (s.stack) entry.stack = s.stack;
    }

    if (single && state.showAvgLine && ds.categories.length >= 2) {
      entry.markLine = {
        silent: true,
        symbol: 'none',
        lineStyle: { type: 'dashed', color: '#d97706', width: 1.5 },
        label: { formatter: `${avgPrefix} {c}`, fontSize: 11, color: '#b45309' },
        data: [{ type: 'average', name: '均值' }],
      };
    }

    return entry;
  });

  const bottom = (ds.categories.length <= 5 ? 34 : 48) + (ds.series.length > 1 ? 22 : 0) + (showZoom ? 24 : 0);

  const option: Record<string, unknown> = {
    color: palette,
    title: titleObj,
    tooltip: {
      ...tooltipStyle,
      trigger: 'axis',
      axisPointer: {
        type: effectiveType === 'line' ? 'line' : 'shadow',
        shadowStyle: { color: 'rgba(37, 99, 235, 0.06)' },
      },
    },
    grid: {
      left: isHorizontal ? 16 : 14,
      right: isHorizontal ? 38 : 20,
      top: ds.subtext ? 58 : 46,
      bottom: isHorizontal ? (ds.series.length > 1 ? 42 : 24) : bottom,
      containLabel: true,
    },
    series: seriesOut,
  };

  if (isHorizontal) {
    option.xAxis = {
      type: 'value',
      name: ds.yName,
      nameTextStyle: { fontSize: 11, color: '#64748b' },
      axisLabel: { fontSize: 12, color: '#475569' },
      splitLine: { lineStyle: { type: 'dashed', color: '#e2e8f0' } },
    };
    option.yAxis = {
      type: 'category',
      inverse: true,
      data: ds.categories,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#cbd5e1' } },
      axisLabel: { fontSize: 12, color: '#475569', width: 120, overflow: 'truncate' },
    };
  } else {
    option.xAxis = {
      type: 'category',
      data: ds.categories,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#cbd5e1' } },
      axisLabel: {
        fontSize: 12,
        color: '#475569',
        interval: 0,
        rotate: ds.categories.length <= 5 ? 0 : 24,
      },
    };
    option.yAxis = {
      type: 'value',
      name: ds.yName,
      nameTextStyle: { fontSize: 11, color: '#64748b' },
      axisLabel: { fontSize: 12, color: '#475569' },
      splitLine: { lineStyle: { type: 'dashed', color: '#e2e8f0' } },
    };
  }

  if (ds.series.length > 1 || hasStack) {
    option.legend = {
      bottom: showZoom ? 26 : 2,
      textStyle: { fontSize: 12, color: '#475569' },
    };
  }
  if (showZoom) {
    option.dataZoom = [
      { type: 'inside' },
      { type: 'slider', height: 16, bottom: 4 },
    ];
  }

  return option;
}

function csvEscape(cell: string): string {
  if (/[",\n\r]/.test(cell)) {
    return `"${cell.replace(/"/g, '""')}"`;
  }
  return cell;
}

export function buildChartCsv(cfg: BiChartConfig, state: ChartViewState): string {
  const rawDs = extractDataset(cfg, state.activeUnit);
  const ds = applySortAndTopN(rawDs, state.sortMode, state.topN);
  const dimHeader = cfg.biMeta?.dimension || '维度';
  const unitSuffix = ds.unit ? `(${ds.unit})` : '';
  const headers = [dimHeader, ...ds.series.map((s) => `${s.name}${s.name.includes('(') || s.name.includes('（') ? '' : unitSuffix}`)];
  const rows = ds.categories.map((cat, idx) => [
    cat,
    ...ds.series.map((s) => String(s.values[idx] ?? 0)),
  ]);
  const lines = [headers, ...rows].map((row) => row.map((c) => csvEscape(String(c))).join(','));
  return `\uFEFF${lines.join('\r\n')}`;
}

const BUSINESS_QUESTION_GUARD = /多少|为什么|怎么|原因|哪些|哪个|谁|明细|分析一下|预测|建议|同比|环比|上周|上月|昨天|今天|本周|本月|查一下|看看.*数据|订单|库存|工单|采购|销售|应付|应收|成本|缺料|委外|利润/;

/**
 * Parse an unambiguous visual-transform follow-up command targeting the last
 * rendered chart (e.g. "改成折线图", "只看前5", "按降序排", "显示均值线").
 * Returns `null` for any business question so it continues to the backend AI.
 */
export function parseChartFollowUpCommand(
  rawInput: string,
  cfg?: BiChartConfig | null,
): ChartFollowUpPatch | null {
  if (!cfg || !isTransformableBiChart(cfg)) return null;
  const text = rawInput.trim();
  if (!text || text.length > 28) return null;
  if (/[?？]/.test(text) && !/能不能换|可以改成/.test(text)) return null;
  if (BUSINESS_QUESTION_GUARD.test(text)) return null;

  const patch: Partial<ChartViewState> = {};
  const summaries: string[] = [];

  if (/^(重置图表|恢复默认|还原图表|恢复原图)$/.test(text) || /重置图表|恢复默认图表/.test(text)) {
    const def = defaultChartViewState(cfg);
    return { patch: def, summary: '已恢复图表默认视图' };
  }

  // Unit switch (only matches units actually provided in biMeta.unitOptions)
  const unitOptions = cfg.biMeta?.unitOptions;
  if (Array.isArray(unitOptions) && unitOptions.length >= 2) {
    for (const opt of unitOptions) {
      const u = opt.unit;
      if (!u) continue;
      const escaped = u.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const re = new RegExp(`(?:切|换|改|用|按).*?${escaped}|^${escaped}$`, 'i');
      if (re.test(text)) {
        patch.activeUnit = u;
        summaries.push(`单位切换为 ${u}`);
        break;
      }
    }
  }

  // Chart type switch
  const allowed = compatibleChartTypes(cfg);
  if (/(折线图|曲线图|趋势图|线图)/.test(text)) {
    if (allowed.includes('line')) {
      patch.chartType = 'line';
      summaries.push('切换为折线图');
    }
  } else if (/(饼图|环形图|圆环图|占比图)/.test(text)) {
    if (allowed.includes('pie')) {
      patch.chartType = 'pie';
      summaries.push('切换为环形饼图');
    }
  } else if (/(横向柱状图|水平柱状图|横排|条形图|横向)/.test(text)) {
    if (allowed.includes('horizontalBar')) {
      patch.chartType = 'horizontalBar';
      summaries.push('切换为横向条形图');
    }
  } else if (/(柱状图|竖向柱状图|竖排|柱形图)/.test(text)) {
    if (allowed.includes('bar')) {
      patch.chartType = 'bar';
      summaries.push('切换为柱状图');
    }
  }

  // Sort mode
  if (/(升序|从小到大|从低到高|正序|最低的在前)/.test(text)) {
    patch.sortMode = 'asc';
    summaries.push('按数值升序排列');
  } else if (/(降序|从大到小|从高到低|倒序|按数值排|排个序|排一下序)/.test(text)) {
    patch.sortMode = 'desc';
    summaries.push('按数值降序排列');
  } else if (/(默认顺序|原始顺序)/.test(text)) {
    patch.sortMode = 'default';
    summaries.push('恢复默认顺序');
  }

  // Top-N
  if (/(前\s*3|前三|top\s*3)/i.test(text)) {
    patch.topN = 3;
    summaries.push('筛选 Top 3');
  } else if (/(前\s*5|前五|top\s*5)/i.test(text)) {
    patch.topN = 5;
    summaries.push('筛选 Top 5');
  } else if (/(前\s*10|前十|top\s*10)/i.test(text)) {
    patch.topN = 10;
    summaries.push('筛选 Top 10');
  } else if (/(全部显示|显示全部|取消筛选|看全部|全部)/.test(text) && /(显示|看|取消|全部)/.test(text)) {
    patch.topN = 'all';
    summaries.push('展示全部数据');
  }

  // Average line toggle
  if (/(隐藏|关闭|去掉|取消|不要).*(均值线|平均线|均线)/.test(text)) {
    patch.showAvgLine = false;
    summaries.push('已隐藏均值参考线');
  } else if (/(显示|打开|开启|加上|添加|加个|画个|要).*(均值线|平均线|均线)/.test(text)) {
    patch.showAvgLine = true;
    summaries.push('已显示均值参考线');
  }

  // Labels toggle
  if (/(隐藏|关闭|去掉|取消|不要).*(数值|数据标签|标签)/.test(text)) {
    patch.showLabels = false;
    summaries.push('已隐藏数据标签');
  } else if (/(显示|打开|开启|加上|标出).*(数值|数据标签|标签)/.test(text)) {
    patch.showLabels = true;
    summaries.push('已显示数据标签');
  }

  if (summaries.length === 0) return null;
  return { patch, summary: `已为你调整图表：${summaries.join('，')}。` };
}
