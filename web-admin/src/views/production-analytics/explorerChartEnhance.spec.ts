import { describe, expect, it } from 'vitest';
import type { FactoryChartSpec } from '@/api/smartbi/factoryExplorer';
import { deriveExplorerTable, enhanceExplorerOption, formatExplorerCell, matchesPresetSpec } from './explorerChartEnhance';

const spec: FactoryChartSpec = {
  version: 1, dataset: 'native_production', chartType: 'bar', seriesBy: 'none',
  x: { dimension: 'product', timeGrain: 'day' },
  y: [{ metric: 'actual_qty', axis: 'auto', seriesType: 'auto' }],
  filters: { productTypeIds: [], processNames: [], onlyCosted: false },
  sort: { by: 'x', order: 'asc' }, topN: 10,
};
const category = (count: number) => ({
  type: 'category', data: Array.from({ length: count }, (_, i) => 'Item ' + i), axisLabel: { margin: 12 },
});
const formatted = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(12345.678);

describe('chart presentation', () => {
  it.each([
    [5, false, 0, 0], [8, true, 0, 24], [10, false, 0, 24],
    [16, true, 0, 24], [17, true, 'auto', 24], [17, false, 0, 24],
  ] as const)('sets label density for %i categories (narrow %s)', (count, narrow, interval, rotate) => {
    const option = enhanceExplorerOption({ xAxis: category(count) }, { ...spec, chartType: 'auto' }, narrow);
    expect(option).toMatchObject({
      xAxis: { axisLabel: { interval, rotate, width: narrow ? 72 : 112, margin: 12, overflow: 'truncate', ellipsis: '…' } },
      grid: { containLabel: true, top: 28, bottom: count > 5 ? 92 : 64, right: narrow ? 20 : 48 },
      tooltip: { confine: true, axisPointer: { type: 'shadow' } },
    });
  });

  it('clones nested metadata and preserves stack colors and backend tooltip settings', () => {
    const point = { value: 25, xValue: 'a', seriesValue: 'b' };
    const original = {
      xAxis: category(8), tooltip: { renderMode: 'richText' },
      series: [{ type: 'bar', seriesValue: 'b', itemStyle: { color: 'red' }, data: [point] }],
    };
    const snapshot = structuredClone(original);
    const result = enhanceExplorerOption(original, { ...spec, chartType: 'stacked_bar' }, false);
    expect(result).toMatchObject({
      tooltip: { confine: true, renderMode: 'richText', axisPointer: { type: 'shadow' } },
      series: [{ ...original.series[0], cursor: 'pointer', barMaxWidth: 44, emphasis: { focus: 'series' },
        itemStyle: { color: 'red', borderRadius: [0, 0, 0, 0] } }],
    });
    expect((result.series as typeof original.series)[0].data[0]).not.toBe(point);
    expect(original).toEqual(snapshot);
  });

  it('formats dual axes and individual series without bridging missing samples', () => {
    const result = enhanceExplorerOption({
      xAxis: [category(10)], yAxis: [{ type: 'value' }, { type: 'value', position: 'right' }],
      series: [{ type: 'bar' }, { type: 'line', yAxisIndex: 1, connectNulls: true, lineStyle: { color: 'green' } }],
    }, { ...spec, chartType: 'combo' }, false);
    expect(result).toMatchObject({
      grid: { top: 46 }, legend: { type: 'scroll', top: 6, itemGap: 14 }, tooltip: { axisPointer: { type: 'cross' } },
      series: [{ itemStyle: { borderRadius: [4, 4, 0, 0] } },
        { connectNulls: false, symbolSize: 7, lineStyle: { color: 'green', width: 2.5 } }],
    });
    const axes = result.yAxis as Array<{ axisLabel: { formatter: (v: number) => string } }>;
    const series = result.series as Array<{ tooltip: { valueFormatter: (v: unknown) => string } }>;
    expect(axes[0].axisLabel.formatter(12345.678)).toBe(formatted);
    expect(axes[1].axisLabel.formatter(25)).toBe('25%');
    expect(series[0].tooltip.valueFormatter(12345.678)).toBe(formatted);
    expect(series[1].tooltip.valueFormatter(25)).toBe('25%');
    expect(series[1].tooltip.valueFormatter(null)).toBe('—');
  });

  it('recognizes a rate on the left axis', () => {
    const result = enhanceExplorerOption({ yAxis: { type: 'value', name: 'Rate' }, series: [{ type: 'line' }] },
      { ...spec, chartType: 'line', y: [{ ...spec.y[0], metric: 'defect_rate' }] }, false);
    expect(result.yAxis).toMatchObject({ nameGap: 10, nameLocation: 'end', nameTextStyle: { align: 'left' } });
    const axis = result.yAxis as { axisLabel: { formatter: (v: number) => string } };
    expect(axis.axisLabel.formatter(0)).toBe('0%');
  });

  it.each(['heatmap', 'scatter'])('keeps %s axes and coordinates intact', chartType => {
    const original = { xAxis: category(8), series: [{ type: chartType, data: [[0, 0, 15]] }] };
    expect(enhanceExplorerOption(original, { ...spec, chartType }, true)).toMatchObject({
      xAxis: original.xAxis, grid: { containLabel: true }, tooltip: { confine: true },
      series: [{ ...original.series[0], cursor: 'pointer' }],
    });
  });

  it('adds staggered build-up animations by series type and honors reducedMotion', () => {
    const combo = enhanceExplorerOption({
      xAxis: category(6),
      series: [{ type: 'bar', data: [1, 2, 3] }, { type: 'line', yAxisIndex: 1, data: [10, 20, 30] }],
    }, { ...spec, chartType: 'combo' }, false);
    expect(combo).toMatchObject({
      animation: true, animationDuration: 760, animationEasing: 'cubicOut', animationDurationUpdate: 520,
    });
    const comboSeries = combo.series as Array<{
      animationDelay?: number | ((idx: number) => number);
      animationDelayUpdate?: (idx: number) => number;
    }>;
    expect((comboSeries[0].animationDelay as (idx: number) => number)(0)).toBe(0);
    expect((comboSeries[0].animationDelay as (idx: number) => number)(2)).toBe(96);
    expect((comboSeries[0].animationDelay as (idx: number) => number)(20)).toBe(620);
    expect(comboSeries[0].animationDelayUpdate?.(2)).toBe(56);
    expect(comboSeries[1].animationDelay).toBe(180);

    const heatmap = enhanceExplorerOption({
      xAxis: category(3), series: [{ type: 'heatmap', data: [[0, 0, 1]] }],
    }, { ...spec, chartType: 'heatmap' }, false);
    const hmDelay = (heatmap.series as Array<{ animationDelay: (idx: number) => number }>)[0].animationDelay;
    expect(hmDelay(2)).toBe(32);
    expect(hmDelay(50)).toBe(480);

    const scatter = enhanceExplorerOption({
      series: [{ type: 'scatter', data: [[1, 2]] }],
    }, { ...spec, chartType: 'scatter' }, false);
    const scDelay = (scatter.series as Array<{ animationDelay: (idx: number) => number }>)[0].animationDelay;
    expect(scDelay(3)).toBe(120);
    expect(scDelay(30)).toBe(560);

    const reduced = enhanceExplorerOption({
      xAxis: category(4), series: [{ type: 'bar', data: [1, 2] }],
    }, spec, false, true);
    expect(reduced.animation).toBe(false);
    expect((reduced.series as Array<Record<string, unknown>>)[0].animationDelay).toBeUndefined();
  });

  it('adds mean markLine, dataZoom slider, and preserves comparison dashed series', () => {
    const enhanced = enhanceExplorerOption({
      xAxis: category(10),
      series: [
        { type: 'bar', name: 'Current', data: [10, 20, 30, 40, 50, 60, 70, 80, 90, 100] },
        { type: 'line', name: 'Prior', isComparison: true, data: [8, 18, 28, 38, 48, 58, 68, 78, 88, 98] },
      ],
    }, { ...spec, chartType: 'bar' }, false, false, { showMeanLine: true, enableZoom: true });
    expect(enhanced.dataZoom).toHaveLength(2);
    expect((enhanced.grid as { bottom: number }).bottom).toBe(126);
    const outSeries = enhanced.series as Array<Record<string, unknown>>;
    expect(outSeries[0].markLine).toBeTruthy();
    expect(outSeries[1].markLine).toBeUndefined();
    expect(outSeries[1].lineStyle).toMatchObject({ type: 'dashed' });
    expect(outSeries[1].cursor).toBe('default');
  });

  it('mutes __others__ bar, supports horizontal bar + compact data labels + 4-quadrant scatter', () => {
    const horiz = enhanceExplorerOption({
      xAxis: category(3),
      yAxis: [{ type: 'value', name: 'Qty' }],
      series: [{ type: 'bar', name: 'Qty', data: [12000, 3000, 50000] }],
    }, { ...spec, chartType: 'bar' }, false, false, {
      horizontal: true,
      showDataLabels: true,
      xKeys: ['P1', 'P2', '__others__'],
    });
    expect((horiz.yAxis as { type: string; inverse: boolean }).type).toBe('category');
    expect((horiz.yAxis as { inverse: boolean }).inverse).toBe(true);
    expect((horiz.xAxis as { type: string }).type).toBe('value');
    const hSeries = (horiz.series as Array<{ data: unknown[]; label: { show: boolean; position: string } }>)[0];
    expect(hSeries.label.show).toBe(true);
    expect(hSeries.label.position).toBe('right');
    expect((hSeries.data[2] as { itemStyle: { borderType: string } }).itemStyle.borderType).toBe('dashed');

    const scat = enhanceExplorerOption({
      xAxis: { type: 'value', name: 'Qty' },
      yAxis: { type: 'value', name: 'Yield' },
      series: [{
        type: 'scatter',
        data: [
          { name: 'A', value: [10, 90] },
          { name: 'B', value: [30, 80] },
        ],
      }],
    }, { ...spec, chartType: 'scatter', y: [{ metric: 'good_qty', axis: 'auto', seriesType: 'auto' }, { metric: 'defect_rate', axis: 'auto', seriesType: 'auto' }] }, false);
    const sSeries = (scat.series as Array<{ label: { show: boolean }; markLine: { data: Array<Record<string, number>> } }>)[0];
    expect(sSeries.label.show).toBe(true);
    expect(sSeries.markLine.data).toEqual([{ xAxis: 20, label: { position: 'insideStartBottom' } }, { yAxis: 85 }]);
  });

  it('normalizes 100% stacked bars and combines mean + target reference lines cleanly', () => {
    const pct = enhanceExplorerOption({
      xAxis: category(2),
      yAxis: { type: 'value' },
      series: [
        { type: 'bar', name: 'Material', stack: 't', data: [80, 50] },
        { type: 'bar', name: 'Labor', stack: 't', data: [20, 50] },
      ],
    }, { ...spec, chartType: 'stacked_bar', seriesBy: 'cost_component' }, false, true, {
      percentStack: true,
      showDataLabels: true,
      showMeanLine: true,
      targetLine: 65,
      targetLabel: 'Target',
    });
    const pSeries = pct.series as Array<{ data: number[]; markLine?: { data: Array<Record<string, unknown>> } }>;
    expect(pSeries[0].data).toEqual([80, 50]);
    expect(pSeries[1].data).toEqual([20, 50]);
    expect((pct.yAxis as { max?: number }).max).toBe(100);
    expect(pSeries[0].markLine?.data).toHaveLength(2);
    expect(pSeries[0].markLine?.data[0].type).toBe('average');
    expect(pSeries[0].markLine?.data[1].yAxis).toBe(65);

    const horizTarget = enhanceExplorerOption({
      xAxis: category(2),
      yAxis: { type: 'value' },
      series: [{ type: 'bar', data: [100, 200] }],
    }, { ...spec, chartType: 'bar' }, false, true, {
      horizontal: true,
      targetLine: 150,
    });
    const hTarget = (horizTarget.series as Array<{ markLine?: { data: Array<Record<string, unknown>> } }>)[0];
    expect(hTarget.markLine?.data[0].xAxis).toBe(150);
  });

  it('adds Pareto 80/20 cumulative line on single-metric bars and BCG quadrant labels on scatter', () => {
    const pareto = enhanceExplorerOption({
      xAxis: category(3),
      yAxis: { type: 'value' },
      series: [{ type: 'bar', name: 'Qty', data: [600, 300, 100] }],
    }, { ...spec, chartType: 'bar' }, false, true, { showPareto: true, paretoLabel: '累计占比' });
    const pSeries = pareto.series as Array<{ type?: string; data?: number[]; yAxisIndex?: number; markLine?: { data: Array<{ yAxis: number }> } }>;
    expect(pSeries).toHaveLength(2);
    expect(pSeries[1]).toMatchObject({ type: 'line', yAxisIndex: 1, data: [60, 90, 100] });
    expect(pSeries[1].markLine?.data[0].yAxis).toBe(80);
    expect(Array.isArray(pareto.yAxis)).toBe(true);
    expect((pareto.yAxis as Array<{ max?: number }>)[1].max).toBe(100);

    const scatCost = enhanceExplorerOption({
      xAxis: { type: 'value', name: 'Qty' },
      yAxis: { type: 'value', name: 'Unit cost' },
      series: [{ type: 'scatter', data: [{ name: 'A', value: [10, 50] }, { name: 'B', value: [30, 20] }] }],
    }, {
      ...spec, chartType: 'scatter',
      y: [{ metric: 'output_qty', axis: 'auto', seriesType: 'auto' }, { metric: 'unit_cost', axis: 'auto', seriesType: 'auto' }],
    }, false, true, { locale: 'zh-CN' });
    const graphics = scatCost.graphic as Array<{ style: { text: string } }>;
    expect(graphics).toHaveLength(4);
    expect(graphics.some(g => g.style.text.includes('高产高本'))).toBe(true);
    expect(graphics.some(g => g.style.text.includes('高产优效'))).toBe(true);

    const scatYieldEn = enhanceExplorerOption({
      xAxis: { type: 'value', name: 'Qty' },
      yAxis: { type: 'value', name: 'Yield' },
      series: [{ type: 'scatter', data: [{ name: 'A', value: [10, 90] }, { name: 'B', value: [30, 80] }] }],
    }, {
      ...spec, chartType: 'scatter',
      y: [{ metric: 'good_qty', axis: 'auto', seriesType: 'auto' }, { metric: 'weighted_yield_rate', axis: 'auto', seriesType: 'auto' }],
    }, false, true, { locale: 'en-US' });
    expect((scatYieldEn.graphic as Array<{ style: { text: string } }>)[0].style.text).toContain('Star');
    const markLineData = ((scatYieldEn.series as Array<{ markLine?: { data?: Array<{ label?: { position?: string } }> } }>)[0]).markLine?.data;
    expect(markLineData?.[0].label?.position).toBe('insideStartBottom');
  });
});

describe('table and drill keys', () => {
  it('prefers a supplied table, even when explicitly empty, and skips unavailable charts', () => {
    const columns = [{ key: 'total', label: 'Total' }];
    const rows: Record<string, unknown>[] = [];
    const echartsOption = { xAxis: category(2), series: [{ type: 'bar', data: [0, 1] }] };
    const table = deriveExplorerTable({ status: 'ok', columns, rows, echartsOption });
    expect(table.rows).toBe(rows);
    expect(table.columns).toBe(columns);
    expect(deriveExplorerTable({ status: 'forbidden', echartsOption })).toEqual({ columns: [], rows: [] });
  });

  it('pairs category rows with raw keys, including zero and null values', () => {
    expect(deriveExplorerTable({ status: 'ok', resolvedSpec: spec, xKeys: ['raw'], echartsOption: {
      xAxis: category(2), series: [{ name: 'Qty', data: [{ value: 0 }, 2] }, { data: [null, 12] }],
    } }, { product: 'Product' })).toEqual({
      columns: [{ key: 'label', label: 'Product' }, { key: 's0', label: 'Qty' }, { key: 's1', label: 'S2' }],
      rows: [{ label: 'Item 0', _xValue: 'raw', s0: 0, s1: null }, { label: 'Item 1', _xValue: 'Item 1', s0: 2, s1: 12 }],
    });
  });

  it('flattens grouped scatter points including bubble size', () => {
    const table = deriveExplorerTable({ status: 'ok', echartsOption: {
      xAxis: { name: 'Qty' }, yAxis: { name: 'Cost' },
      series: [
        { type: 'scatter', data: [{ name: 'A', xValue: 'x', seriesValue: 's', value: [2, 3, 4] }] },
        { type: 'scatter', data: [{ name: 'B', value: [0, 7, null] }] },
      ],
    } });
    expect(table.columns.map(c => c.label)).toEqual(['X', 'Qty', 'Cost', 'D3']);
    expect(table.rows).toEqual([
      { name: 'A', _xValue: 'x', _seriesValue: 's', d0: 2, d1: 3, d2: 4 },
      { name: 'B', _xValue: 'B', _seriesValue: null, d0: 0, d1: 7, d2: null },
    ]);
  });

  it('uses sparse heatmap coordinates instead of point order', () => {
    const table = deriveExplorerTable({ status: 'ok', xKeys: ['a', 'b'], seriesKeys: ['s'], echartsOption: {
      xAxis: category(2), yAxis: { data: ['Group'] }, series: [{ type: 'heatmap', data: [[1, 0, 0]] }],
    } });
    expect(table.rows).toEqual([{ x: 'Item 1', series: 'Group', value: 0, _xValue: 'b', _seriesValue: 's' }]);
  });
});

it('formats cells without coercing identifiers or hiding zero', () => {
  expect([undefined, null, '', true, false, 0, 12345.678, '0001', Infinity].map(formatExplorerCell))
    .toEqual(['—', '—', '—', '✓', '—', '0', formatted, '0001', 'Infinity']);
});

it('matches resolved presets despite filters, but rejects changes to chart identity', () => {
  expect(matchesPresetSpec({ ...spec, chartType: 'auto', filters: { ...spec.filters, unit: 'KG', startDate: '2026-01-01' },
    topN: 5 }, spec)).toBe(true);
  for (const patch of [{ dataset: 'other' }, { x: { ...spec.x, dimension: 'date' } }, { seriesBy: 'unit' },
    { chartType: 'line' }, { y: [{ ...spec.y[0], metric: 'defect_rate' }] }, { y: [] }]) {
    expect(matchesPresetSpec({ ...spec, ...patch }, spec)).toBe(false);
  }
});
