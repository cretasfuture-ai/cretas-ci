import type { ExplorerQueryData, ExplorerTable, FactoryChartSpec } from '@/api/smartbi/factoryExplorer';

const numbers = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

export function formatExplorerCell(value: unknown): string {
  if (value == null || value === '' || value === false) return '—';
  if (value === true) return '✓';
  if (typeof value === 'number' && Number.isFinite(value)) return numbers.format(value);
  return String(value);
}

function resolvedType(spec: FactoryChartSpec) {
  if (spec.chartType !== 'auto') return spec.chartType;
  if (spec.seriesBy === 'cost_component') return 'stacked_bar';
  return spec.x.dimension === 'date' ? 'line' : 'bar';
}

export function matchesPresetSpec(current: FactoryChartSpec, preset: FactoryChartSpec): boolean {
  return current.dataset === preset.dataset && current.x.dimension === preset.x.dimension
    && current.seriesBy === preset.seriesBy && resolvedType(current) === resolvedType(preset)
    && current.y.length === preset.y.length && current.y.every((y, i) => y.metric === preset.y[i]?.metric);
}

type Fields = Record<string, unknown>;
interface Axis extends Fields {
  name?: string;
  data?: unknown[];
  axisLabel?: Fields;
  nameTextStyle?: Fields;
}
interface Series extends Fields {
  name?: string;
  yAxisIndex?: number;
  data?: unknown[];
  itemStyle?: Fields;
  lineStyle?: Fields;
  emphasis?: Fields;
  tooltip?: Fields;
}
interface ChartOption extends Fields {
  xAxis?: Axis | Axis[];
  yAxis?: Axis | Axis[];
  tooltip?: Fields;
  grid?: Fields;
  legend?: Fields;
  series?: Series[];
}

function axes(axis?: Axis | Axis[]) {
  return Array.isArray(axis) ? axis : axis ? [axis] : [];
}

function pointValue(point: unknown) {
  return point && typeof point === 'object' && 'value' in point ? point.value : point;
}

function formatValue(value: unknown, percent = false) {
  return formatExplorerCell(value) + (percent && typeof value === 'number' && Number.isFinite(value) ? '%' : '');
}

export interface EnhanceExplorerExtras {
  showMeanLine?: boolean;
  enableZoom?: boolean;
}

export function enhanceExplorerOption(
  option: Fields,
  spec: FactoryChartSpec,
  narrow: boolean,
  reducedMotion = false,
  extras?: EnhanceExplorerExtras,
): Fields {
  const enhanced: ChartOption = structuredClone(option);
  const series = enhanced.series ?? [];
  const x = axes(enhanced.xAxis)[0];
  const y = axes(enhanced.yAxis);
  const type = resolvedType(spec);
  const category = x?.type === 'category' && ['bar', 'stacked_bar', 'line', 'combo'].includes(type);
  const count = category && Array.isArray(x.data) ? x.data.length : 0;
  const hasZoom = Boolean(extras?.enableZoom && category && count > 8);
  const hasLegend = enhanced.legend ? enhanced.legend.show !== false : series.length > 1;
  const isRate = (i: number) => spec.y[i]?.metric.endsWith('_rate') ?? false;
  const percentAxis = (axis: Axis, i: number) => axis.name === '%' || axis.position === 'right' || i === 1
    || (type === 'scatter' ? isRate(1) : spec.y.length > 0 && spec.y.every((_, j) => isRate(j)));

  if (reducedMotion) {
    enhanced.animation = false;
  } else {
    enhanced.animation = true;
    enhanced.animationDuration = 760;
    enhanced.animationEasing = 'cubicOut';
    enhanced.animationDurationUpdate = 520;
    enhanced.animationEasingUpdate = 'cubicInOut';
  }

  enhanced.tooltip = { ...enhanced.tooltip, confine: true, valueFormatter: formatExplorerCell };
  if (hasLegend) {
    enhanced.legend = { ...enhanced.legend, type: 'scroll', top: 6, itemGap: 14 };
  }
  if (category) {
    x.axisLabel = {
      ...x.axisLabel, interval: count > 16 && narrow ? 'auto' : 0, rotate: count > 5 ? 24 : 0,
      width: narrow ? 72 : 112, overflow: 'truncate', ellipsis: '…', fontSize: 12, color: '#475569',
    };
    const baseBottom = count > 5 ? 92 : 64;
    enhanced.grid = {
      ...enhanced.grid, containLabel: true, left: narrow ? 8 : 20, right: narrow ? 20 : 48,
      top: hasLegend ? 46 : 28, bottom: hasZoom ? baseBottom + 34 : baseBottom,
    };
    enhanced.tooltip.axisPointer = { type: type === 'bar' || type === 'stacked_bar' ? 'shadow' : 'cross' };
    if (hasZoom) {
      enhanced.dataZoom = [
        { type: 'inside', xAxisIndex: 0 },
        { type: 'slider', xAxisIndex: 0, height: 18, bottom: 8, borderColor: '#cbd5e1', fillerColor: 'rgba(37, 99, 235, 0.14)' },
      ];
    }
  } else if (type === 'scatter' || type === 'heatmap') {
    enhanced.grid = {
      ...enhanced.grid, containLabel: true, left: type === 'scatter' ? 48 : 16,
      right: narrow ? 20 : 40, top: hasLegend ? 46 : 28, bottom: type === 'scatter' ? 60 : 76,
    };
  }

  y.forEach((axis, i) => {
    if (axis.type !== 'value') return;
    const percent = percentAxis(axis, i);
    axis.nameGap = 10;
    if (axis.name && axis.name !== '%') {
      // Place long metric names above the plot, clear of the tick labels.
      axis.nameLocation = 'end';
      axis.nameTextStyle = { ...axis.nameTextStyle, align: i === 1 ? 'right' : 'left',
        width: narrow ? 112 : 220, overflow: 'truncate' };
    }
    axis.axisLabel = { ...axis.axisLabel, formatter: (v: number) => formatValue(v, percent) };
  });

  const nonCompSeries = series.filter(s => !s.isComparison);
  series.forEach((s, i) => {
    if (s.isComparison) {
      s.cursor = 'default';
      s.symbolSize = 5;
      s.lineStyle = { width: 2, type: 'dashed', opacity: 0.78, color: '#64748b', ...s.lineStyle };
      s.itemStyle = { opacity: 0.78, color: '#64748b', ...s.itemStyle };
      s.connectNulls = false;
      if (!reducedMotion) {
        s.animationDuration = 820;
        s.animationEasing = 'cubicOut';
        s.animationDelay = 240;
      }
      const compPercent = isRate(0);
      s.tooltip = { ...s.tooltip, valueFormatter: (v: unknown) => formatValue(v, compPercent) };
      return;
    }

    s.cursor = 'pointer';
    if (s.type === 'bar') {
      const stacked = type === 'stacked_bar' || Boolean(s.stack);
      s.barMaxWidth = 44;
      s.itemStyle = { ...s.itemStyle, borderRadius: stacked ? [0, 0, 0, 0] : [4, 4, 0, 0] };
      s.emphasis = { ...s.emphasis, focus: 'series' };
      if (!reducedMotion) {
        s.animationDuration = 720;
        s.animationEasing = 'cubicOut';
        s.animationDelay = (idx: number) => Math.min(idx * 48 + i * 130, 620);
        s.animationDelayUpdate = (idx: number) => Math.min(idx * 28, 320);
      }
    } else if (s.type === 'line') {
      s.symbolSize = 7;
      s.lineStyle = { ...s.lineStyle, width: 2.5 };
      s.connectNulls = false;
      if (!reducedMotion) {
        s.animationDuration = 820;
        s.animationEasing = 'cubicOut';
        s.animationDelay = i * 180;
      }
    } else if (!reducedMotion && s.type === 'scatter') {
      s.animationDuration = 680;
      s.animationDelay = (idx: number) => Math.min(idx * 40 + i * 120, 560);
    } else if (!reducedMotion && s.type === 'heatmap') {
      s.animationDuration = 640;
      s.animationDelay = (idx: number) => Math.min(idx * 16, 480);
    }

    // Optional mean reference line on primary non-comparison series
    if (extras?.showMeanLine && category && s === nonCompSeries[0]) {
      const primaryPercent = isRate(0);
      s.markLine = {
        silent: true,
        symbol: ['none', 'none'],
        lineStyle: { type: 'dashed', color: '#f59e0b', width: 1.5 },
        label: {
          position: 'insideEndTop',
          color: '#b45309',
          fontSize: 11,
          formatter: (p: { value?: unknown }) => formatValue(p?.value, primaryPercent),
        },
        data: [{ type: 'average' }],
      };
    }

    // The engine repeats the ordered metric list for each split.
    const metric = i % spec.y.length;
    const axis = s.yAxisIndex ?? (spec.y[metric]?.axis === 'right' ? 1 : 0);
    const percent = isRate(metric) || axis === 1 || y[axis]?.name === '%';
    s.tooltip = {
      ...s.tooltip,
      valueFormatter: (v: unknown) => {
        if (Array.isArray(v)) {
          if (type === 'heatmap') return formatValue(v[2], isRate(0));
          return v.map((n, j) => formatValue(n, isRate(j))).join(' · ');
        }
        return formatValue(v, percent);
      },
    };
  });
  return enhanced;
}

export function deriveExplorerTable(data: ExplorerQueryData, labels: Record<string, string> = {}): ExplorerTable {
  if (data.columns?.length && data.rows) return { columns: data.columns, rows: data.rows };
  const empty: ExplorerTable = { columns: [], rows: [] };
  if (data.status !== 'ok' || !data.echartsOption) return empty;

  const option: ChartOption = data.echartsOption;
  const series = option.series ?? [];
  if (!series.length) return empty;
  const x = axes(option.xAxis)[0];
  const y = axes(option.yAxis)[0];
  const spec = data.resolvedSpec;
  const dimension = spec?.x.dimension ?? 'X';
  const split = spec?.seriesBy ?? 'Y';
  const xLabel = labels[dimension] || dimension;
  const type = series[0].type;
  if (type === 'scatter') {
    const points = series.flatMap(s => s.data ?? []) as Array<{
      name?: string; xValue?: string; seriesValue?: string | null; value: unknown[];
    }>;
    const count = points.reduce((n, p) => Math.max(n, p.value.length), 0);
    const dimensions = Array.from({ length: count }, (_, i) => {
      const metric = spec?.y[i]?.metric;
      return { key: 'd' + i, label: [x?.name, y?.name][i] || labels[metric] || metric || 'D' + (i + 1) };
    });
    const rows = points.map(p => ({
      name: p.name, _xValue: p.xValue ?? p.name, _seriesValue: p.seriesValue ?? null,
      ...Object.fromEntries(dimensions.map(({ key }, i) => [key, p.value[i]])),
    }));
    return { columns: [{ key: 'name', label: xLabel }, ...dimensions], rows };
  }
  if (!Array.isArray(x?.data)) return empty;
  if (type === 'heatmap') {
    const columns = [
      { key: 'x', label: x.name || xLabel }, { key: 'series', label: y?.name || labels[split] || split },
      { key: 'value', label: series[0].name || 'S1' },
    ];
    const rows = series.flatMap(s => (s.data ?? []).map(point => {
      const [xi, yi, value] = pointValue(point) as [number, number, unknown];
      return {
        x: pointValue(x.data[xi]), series: pointValue(y?.data?.[yi]), value,
        _xValue: data.xKeys?.[xi], _seriesValue: data.seriesKeys?.[yi],
      };
    }));
    return { columns, rows };
  }
  if (x.type !== 'category') return empty;
  const columns = [
    { key: 'label', label: x.name || xLabel },
    ...series.map((s, i) => ({ key: 's' + i, label: s.name || 'S' + (i + 1) })),
  ];
  const rows = x.data.map((item, i) => {
    const label = pointValue(item);
    const row: Fields = { label, _xValue: data.xKeys?.[i] ?? label };
    series.forEach((s, j) => { row['s' + j] = pointValue(s.data?.[i]); });
    return row;
  });
  return { columns, rows };
}
