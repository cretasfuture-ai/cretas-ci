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
  showDataLabels?: boolean;
  horizontal?: boolean;
  xKeys?: string[];
  percentStack?: boolean;
  showPareto?: boolean;
  paretoLabel?: string;
  locale?: string;
  targetLine?: number | null;
  targetLabel?: string | null;
}

export function formatCompactNumber(value: unknown, percent = false): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  if (percent) return `${new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(value)}%`;
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(abs >= 10_000_000 ? 0 : 1)}M`;
  if (abs >= 10_000) return `${(value / 1_000).toFixed(abs >= 100_000 ? 0 : 1)}k`;
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: abs >= 100 ? 0 : 1 }).format(value);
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
  const horizontal = Boolean(
    extras?.horizontal && category && (type === 'bar' || type === 'stacked_bar') && y.length <= 1,
  );
  const hasZoom = Boolean(extras?.enableZoom && category && count > 8 && !horizontal);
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
    if (horizontal) {
      const valAxis = y[0] ?? { type: 'value' };
      const percent = percentAxis(valAxis, 0);
      enhanced.yAxis = {
        ...x,
        type: 'category',
        inverse: true,
        axisLabel: {
          ...x.axisLabel, interval: 0, rotate: 0, width: narrow ? 96 : 164,
          overflow: 'truncate', ellipsis: '…', fontSize: 12, color: '#334155',
        },
      };
      enhanced.xAxis = {
        ...valAxis,
        type: 'value',
        nameGap: 10,
        axisLabel: { ...valAxis.axisLabel, formatter: (v: number) => formatValue(v, percent) },
      };
      enhanced.grid = {
        ...enhanced.grid, containLabel: true, left: narrow ? 10 : 16, right: narrow ? 32 : 56,
        top: hasLegend ? 46 : 24, bottom: 32,
      };
    } else {
      x.axisLabel = {
        ...x.axisLabel, interval: count > 16 && narrow ? 'auto' : 0, rotate: count > 5 ? 24 : 0,
        width: narrow ? 72 : 112, overflow: 'truncate', ellipsis: '…', fontSize: 12, color: '#475569',
      };
      const baseBottom = count > 5 ? 92 : 64;
      enhanced.grid = {
        ...enhanced.grid, containLabel: true, left: narrow ? 8 : 20, right: narrow ? 20 : 48,
        top: hasLegend ? 46 : 28, bottom: hasZoom ? baseBottom + 34 : baseBottom,
      };
      if (hasZoom) {
        enhanced.dataZoom = [
          { type: 'inside', xAxisIndex: 0 },
          { type: 'slider', xAxisIndex: 0, height: 18, bottom: 8, borderColor: '#cbd5e1', fillerColor: 'rgba(37, 99, 235, 0.14)' },
        ];
      }
    }
    enhanced.tooltip.axisPointer = { type: type === 'bar' || type === 'stacked_bar' ? 'shadow' : 'cross' };
  } else if (type === 'scatter' || type === 'heatmap') {
    enhanced.grid = {
      ...enhanced.grid, containLabel: true, left: type === 'scatter' ? 48 : 16,
      right: narrow ? 20 : 40, top: hasLegend ? 46 : 28, bottom: type === 'scatter' ? 60 : 76,
    };
  }

  if (!horizontal) {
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
  }

  const nonCompSeries = series.filter(s => !s.isComparison);
  const othersIdx = extras?.xKeys ? extras.xKeys.indexOf('__others__') : -1;
  const isPercentStack = Boolean(
    extras?.percentStack && category && type === 'stacked_bar' && nonCompSeries.length >= 2 && count > 0,
  );
  if (isPercentStack) {
    const totals = Array.from({ length: count }, (_, idx) =>
      nonCompSeries.reduce((sum, s) => {
        const raw = pointValue(s.data?.[idx]);
        return sum + (typeof raw === 'number' && Number.isFinite(raw) && raw > 0 ? raw : 0);
      }, 0),
    );
    nonCompSeries.forEach(s => {
      if (!Array.isArray(s.data)) return;
      s.data = s.data.map((d, idx) => {
        const raw = pointValue(d);
        const total = totals[idx];
        const pct = typeof raw === 'number' && Number.isFinite(raw) && total > 0
          ? Number(((raw / total) * 100).toFixed(1))
          : 0;
        return d && typeof d === 'object' ? { ...(d as Fields), value: pct } : pct;
      });
    });
    if (horizontal && enhanced.xAxis && !Array.isArray(enhanced.xAxis)) {
      enhanced.xAxis = {
        ...enhanced.xAxis,
        max: 100,
        axisLabel: { ...enhanced.xAxis.axisLabel, formatter: (v: number) => formatValue(v, true) },
      };
    } else if (y[0]) {
      y[0].max = 100;
      y[0].axisLabel = { ...y[0].axisLabel, formatter: (v: number) => formatValue(v, true) };
    }
  }

  // Compute quadrant mean crosshairs for scatter plots
  let scatterMeans: { x: number; y: number } | null = null;
  if (type === 'scatter') {
    const pts = nonCompSeries.flatMap(s => (s.data ?? []) as Array<{ value?: unknown[] }>)
      .map(p => (Array.isArray(p?.value) ? p.value : null))
      .filter((v): v is number[] => Boolean(v && typeof v[0] === 'number' && Number.isFinite(v[0]) && typeof v[1] === 'number' && Number.isFinite(v[1])));
    if (pts.length >= 2) {
      scatterMeans = {
        x: pts.reduce((a, v) => a + v[0], 0) / pts.length,
        y: pts.reduce((a, v) => a + v[1], 0) / pts.length,
      };
    }
  }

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
    const metricIdx = i % spec.y.length;
    const axisIdx = s.yAxisIndex ?? (spec.y[metricIdx]?.axis === 'right' ? 1 : 0);
    const percent = isPercentStack || isRate(metricIdx) || axisIdx === 1 || y[axisIdx]?.name === '%';

    // Visually de-emphasize the synthetic "__others__" bucket so real products stand out
    if (othersIdx >= 0 && s.type === 'bar' && Array.isArray(s.data) && othersIdx < s.data.length) {
      const raw = s.data[othersIdx];
      const val = pointValue(raw);
      if (val != null) {
        const baseObj = raw && typeof raw === 'object' ? (raw as Fields) : { value: raw };
        s.data = s.data.map((d, idx) => idx === othersIdx ? {
          ...baseObj,
          itemStyle: {
            color: '#94a3b8',
            borderColor: '#64748b',
            borderWidth: 1,
            borderType: 'dashed',
            opacity: 0.72,
          },
        } : d);
      }
    }

    if (s.type === 'bar') {
      const stacked = type === 'stacked_bar' || Boolean(s.stack);
      s.barMaxWidth = horizontal ? 28 : 44;
      s.itemStyle = {
        ...s.itemStyle,
        borderRadius: stacked ? [0, 0, 0, 0] : (horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]),
      };
      s.emphasis = {
        ...s.emphasis,
        focus: 'series',
        itemStyle: { shadowBlur: 14, shadowColor: 'rgba(79, 70, 229, 0.28)' },
      };
      if (extras?.showDataLabels && (!stacked || nonCompSeries.length === 1)) {
        s.label = {
          show: true,
          position: horizontal ? 'right' : 'top',
          distance: 5,
          fontSize: 11,
          color: '#334155',
          formatter: (p: { value?: unknown }) => formatCompactNumber(p?.value, percent),
        };
        s.labelLayout = { hideOverlap: true };
      }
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
      if (type === 'line' && nonCompSeries.length === 1) {
        s.areaStyle = { opacity: 0.07 };
      }
      if (extras?.showDataLabels) {
        s.label = {
          show: true,
          position: 'top',
          distance: 5,
          fontSize: 11,
          color: '#334155',
          formatter: (p: { value?: unknown }) => formatCompactNumber(p?.value, percent),
        };
        s.labelLayout = { hideOverlap: true };
      }
      if (!reducedMotion) {
        s.animationDuration = 820;
        s.animationEasing = 'cubicOut';
        s.animationDelay = i * 180;
      }
    } else if (s.type === 'scatter') {
      s.label = {
        show: true,
        position: 'top',
        distance: 6,
        fontSize: 11,
        color: '#334155',
        formatter: '{b}',
      };
      s.labelLayout = { hideOverlap: true };
      s.emphasis = {
        ...s.emphasis,
        scale: 1.45,
        itemStyle: { shadowBlur: 16, shadowColor: 'rgba(79, 70, 229, 0.35)' },
      };
      if (scatterMeans && s === nonCompSeries[0]) {
        s.markLine = {
          silent: true,
          symbol: ['none', 'none'],
          lineStyle: { type: 'dashed', color: '#94a3b8', width: 1.2 },
          label: {
            backgroundColor: 'rgba(255,255,255,0.94)',
            borderColor: '#cbd5e1',
            borderWidth: 1,
            borderRadius: 4,
            padding: [2, 6],
            color: '#475569',
            fontSize: 11,
            formatter: (p: { value?: unknown }) => formatExplorerCell(p?.value),
          },
          data: [{ xAxis: scatterMeans.x, label: { position: 'insideStartBottom' } }, { yAxis: scatterMeans.y }],
        };
        const yMetric = spec.y[1]?.metric ?? '';
        const lowerBetter = yMetric === 'defect_rate' || yMetric === 'unit_cost';
        const loc = (extras?.locale || '').startsWith('en') ? 'en' : (extras?.locale || '').startsWith('it') ? 'it' : 'zh';
        const qLabels = lowerBetter
          ? {
              zh: { tr: '高产高本 · 优先改善', br: '高产优效 · 核心标杆', tl: '小批高耗 · 待复核', bl: '小批低耗' },
              en: { tr: 'High vol / High cost', br: 'High vol / Efficient', tl: 'Low vol / High cost', bl: 'Low vol / Low cost' },
              it: { tr: 'Alto vol. / Alto costo', br: 'Alto vol. / Efficiente', tl: 'Basso vol. / Alto costo', bl: 'Basso vol. / Basso costo' },
            }[loc]
          : {
              zh: { tr: '高产标杆', br: '高产待改善', tl: '小批优质', bl: '低产观察' },
              en: { tr: 'Star (High / High)', br: 'Fix yield (High / Low)', tl: 'Niche (Low / High)', bl: 'Monitor (Low / Low)' },
              it: { tr: 'Top (Alto / Alta)', br: 'Migliorare (Alto / Bassa)', tl: 'Nicchia (Basso / Alta)', bl: 'Osservare (Basso / Bassa)' },
            }[loc];
        const pillStyle = (fill: string, stroke: string) => ({
          fill, font: '600 11px sans-serif',
          backgroundColor: stroke, borderRadius: 4, padding: [3, 7],
        });
        enhanced.graphic = [
          { type: 'text', silent: true, z: 2, right: narrow ? 26 : 48, top: hasLegend ? 54 : 36,
            style: { text: qLabels.tr, ...pillStyle(lowerBetter ? '#b45309' : '#047857', lowerBetter ? 'rgba(255,251,235,0.88)' : 'rgba(236,253,245,0.88)') } },
          { type: 'text', silent: true, z: 2, right: narrow ? 26 : 48, bottom: 72,
            style: { text: qLabels.br, ...pillStyle(lowerBetter ? '#047857' : '#b45309', lowerBetter ? 'rgba(236,253,245,0.88)' : 'rgba(255,251,235,0.88)') } },
          { type: 'text', silent: true, z: 2, left: narrow ? 56 : 68, top: hasLegend ? 54 : 36,
            style: { text: qLabels.tl, ...pillStyle('#475569', 'rgba(241,245,249,0.86)') } },
          { type: 'text', silent: true, z: 2, left: narrow ? 56 : 68, bottom: 72,
            style: { text: qLabels.bl, ...pillStyle('#64748b', 'rgba(248,250,252,0.86)') } },
        ];
      }
      if (!reducedMotion) {
        s.animationDuration = 680;
        s.animationDelay = (idx: number) => Math.min(idx * 40 + i * 120, 560);
      }
    } else if (!reducedMotion && s.type === 'heatmap') {
      s.animationDuration = 640;
      s.animationDelay = (idx: number) => Math.min(idx * 16, 480);
    }

    // Optional mean & target reference lines with crisp white-pill badges (can coexist cleanly)
    if (s === nonCompSeries[0] && category) {
      const refData: Fields[] = [];
      const primaryPercent = isPercentStack || isRate(0);
      if (extras?.showMeanLine) {
        refData.push({
          type: 'average',
          lineStyle: { type: 'dashed', color: '#f59e0b', width: 1.5 },
          label: {
            position: 'insideEndTop',
            color: '#b45309',
            fontSize: 11,
            fontWeight: 600,
            backgroundColor: 'rgba(255,255,255,0.94)',
            borderColor: '#fcd34d',
            borderWidth: 1,
            borderRadius: 4,
            padding: [2, 6],
            formatter: (p: { value?: unknown }) => formatValue(p?.value, primaryPercent),
          },
        });
      }
      if (typeof extras?.targetLine === 'number' && Number.isFinite(extras.targetLine)) {
        const targetVal = extras.targetLine;
        const formattedTarget = formatValue(targetVal, primaryPercent);
        const badgeText = extras.targetLabel ? `${extras.targetLabel} (${formattedTarget})` : formattedTarget;
        refData.push({
          ...(horizontal ? { xAxis: targetVal } : { yAxis: targetVal }),
          lineStyle: { type: 'dashed', color: '#e11d48', width: 1.6 },
          label: {
            position: 'insideEndTop',
            color: '#be123c',
            fontSize: 11,
            fontWeight: 600,
            backgroundColor: 'rgba(255,255,255,0.96)',
            borderColor: '#fda4af',
            borderWidth: 1,
            borderRadius: 4,
            padding: [2, 6],
            formatter: () => badgeText,
          },
        });
      }
      if (refData.length) {
        s.markLine = {
          silent: true,
          symbol: ['none', 'none'],
          data: refData,
        };
      }
    }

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

  // Pareto 80/20 cumulative percentage line on single-metric vertical bars
  const wantsPareto = Boolean(
    extras?.showPareto
    && category
    && !horizontal
    && !isRate(0)
    && type === 'bar'
    && nonCompSeries.length === 1
    && count >= 2
    && Array.isArray(nonCompSeries[0].data),
  );
  if (wantsPareto) {
    const rawVals = (nonCompSeries[0].data as unknown[]).map(d => {
      const v = pointValue(d);
      return typeof v === 'number' && Number.isFinite(v) && v > 0 ? v : 0;
    });
    const total = rawVals.reduce((a, b) => a + b, 0);
    if (total > 0) {
      let running = 0;
      const cumData = rawVals.map(v => {
        running += v;
        return Number(((running / total) * 100).toFixed(1));
      });
      const leftAxis = y[0] ?? { type: 'value' };
      enhanced.yAxis = [
        leftAxis,
        {
          type: 'value',
          position: 'right',
          min: 0,
          max: 100,
          name: '%',
          nameGap: 10,
          splitLine: { show: false },
          axisLabel: { formatter: (v: number) => `${v}%` },
        },
      ];
      enhanced.legend = { ...enhanced.legend, type: 'scroll', top: 6, itemGap: 14 };
      enhanced.grid = { ...enhanced.grid, top: 46, right: narrow ? 40 : 58 };
      enhanced.series = [
        ...(enhanced.series ?? []),
        {
          name: extras?.paretoLabel || 'Cumulative %',
          type: 'line',
          yAxisIndex: 1,
          smooth: 0.2,
          symbolSize: 6,
          lineStyle: { color: '#6366f1', width: 2.2 },
          itemStyle: { color: '#6366f1' },
          data: cumData,
          markLine: {
            silent: true,
            symbol: ['none', 'none'],
            lineStyle: { type: 'dashed', color: '#8b5cf6', width: 1.3 },
            label: {
              position: 'insideEndTop',
              color: '#6d28d9',
              fontSize: 11,
              fontWeight: 600,
              backgroundColor: 'rgba(255,255,255,0.94)',
              borderColor: '#ddd6fe',
              borderWidth: 1,
              borderRadius: 4,
              padding: [2, 5],
              formatter: () => '80%',
            },
            data: [{ yAxis: 80 }],
          },
          tooltip: { valueFormatter: (v: unknown) => formatValue(v, true) },
        },
      ];
    }
  }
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
