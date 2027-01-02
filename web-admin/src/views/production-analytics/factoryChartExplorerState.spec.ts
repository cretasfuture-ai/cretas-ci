import { describe, expect, it } from 'vitest';
import type { ExplorerCatalogData, FactoryChartSpec } from '@/api/smartbi/factoryExplorer';
import { applySpecPatch, diffChangedControls, pushSpecHistory, sanitizeSpecForCatalog, smartChartTypePatch } from './factoryChartExplorerState';

const base: FactoryChartSpec = {
  version: 1,
  dataset: 'native_production', x: { dimension: 'date', timeGrain: 'week' },
  y: [{ metric: 'output', axis: 'left', seriesType: 'auto' }], seriesBy: 'none', chartType: 'bar',
  filters: { startDate: '2026-11-01', unit: 'kg', productTypeIds: ['A'], processNames: ['cut'], onlyCosted: false },
  sort: { by: 'x', order: 'asc' }, topN: 10,
};
const option = (id: string) => ({ id, label: id });
const catalog: ExplorerCatalogData = {
  dataset: base.dataset, locale: 'zh-CN', canViewPrice: false, defaultSpec: base, datasets: [option(base.dataset)],
  dimensions: [option('date')], timeGrains: [option('week')], seriesBy: [option('none')],
  metrics: [{ ...option('output'), requiresPrice: false, unitSensitive: true, unit: '' }],
  products: [{ code: 'A', name: 'A' }], processes: ['cut'], units: [{ unit: 'kg', rowCount: 12 }],
  chartTypes: [option('bar')], presets: [],
};

describe('explorer state', () => {
  it('merges nested fields, replaces metrics and honors explicit clears', () => {
    const next = applySpecPatch(base, {
      filters: { unit: null, onlyCosted: false, processNames: [] }, sort: { order: 'desc' },
      x: { timeGrain: 'day' }, y: [{ metric: 'rate', axis: 'right', seriesType: 'line' }], topN: null,
    });
    expect(next).toEqual({
      ...base, topN: null, x: { dimension: 'date', timeGrain: 'day' }, sort: { by: 'x', order: 'desc' },
      y: [{ metric: 'rate', axis: 'right', seriesType: 'line' }], filters: {
        startDate: '2026-11-01', unit: null, onlyCosted: false, productTypeIds: ['A'], excludeProductTypeIds: [],
        processNames: [], excludeProcessNames: [],
      },
      includeOthers: false,
      compareMode: 'none',
    });
    expect(base.filters.unit).toBe('kg');
    expect(applySpecPatch(base, { y: [] }).y).toEqual([]);
    expect(applySpecPatch(base, {})).toMatchObject(base);
  });

  it('snapshots nested values and deduplicates only consecutive canonical matches', () => {
    const snapshot = pushSpecHistory([], base);
    expect(snapshot[0]?.filters.productTypeIds).not.toBe(base.filters.productTypeIds);
    const reordered = { ...base, x: { timeGrain: 'week', dimension: 'date' } };
    expect(pushSpecHistory(snapshot, reordered)).toHaveLength(1);
    const history = pushSpecHistory(snapshot, { ...base, topN: 5 });
    expect(pushSpecHistory(history, base).map(item => item.topN)).toEqual([10, 5, 10]);
    expect(snapshot).toHaveLength(1);
  });

  it('keeps the newest 15 by default and honors smaller bounds', () => {
    let history: FactoryChartSpec[] = [];
    for (let topN = 1; topN <= 20; topN++) history = pushSpecHistory(history, { ...base, topN });
    expect(history).toHaveLength(15);
    expect(history[0]?.topN).toBe(6);
    expect(pushSpecHistory(history, base, 2).map(s => s.topN)).toEqual([20, 10]);
    expect(pushSpecHistory(history, base, 0)).toEqual([]);
  });

  it('distinguishes grain from dimension, ignores key order and tracks each control', () => {
    expect(diffChangedControls(base, applySpecPatch(base, { x: { timeGrain: 'month' } }))).toEqual(['timeGrain']);
    expect(diffChangedControls(base, { ...base, sort: { order: 'asc', by: 'x' } })).toEqual([]);
    expect(diffChangedControls(base, applySpecPatch(base, {
      dataset: 'external_cost', x: { dimension: 'product' }, y: [], chartType: 'line', seriesBy: 'unit',
      filters: { unit: null, productTypeIds: [], processNames: [], onlyCosted: true },
      sort: { order: 'desc' }, topN: null,
    }))).toEqual(['dataset', 'x', 'y', 'seriesBy', 'chartType', 'unit', 'sort', 'topN', 'productTypeIds', 'processNames', 'onlyCosted']);
  });

  it('retains valid selections and removes unavailable filters, dimensions and metrics', () => {
    expect(sanitizeSpecForCatalog(base, catalog)).toMatchObject(base);
    const previous = applySpecPatch(base, {
      dataset: 'external_cost', x: { dimension: 'line', timeGrain: 'month' },
      y: [{ metric: 'cost', axis: 'right', seriesType: 'auto' }, ...base.y], seriesBy: 'line', chartType: 'pie',
      filters: { productTypeIds: ['A', 'B'], unit: 'box', processNames: ['old', 'cut'], onlyCosted: true },
      sort: { by: 'cost' },
    });
    expect(sanitizeSpecForCatalog(previous, catalog)).toMatchObject({ ...base, filters: { ...base.filters, unit: null } });
    expect(previous.y).toHaveLength(2);
  });

  it('does not restore forbidden metrics from stale defaults, even with no replacements', () => {
    const stale = applySpecPatch(base, { y: [{ metric: 'cost', axis: 'right', seriesType: 'auto' }] });
    expect(sanitizeSpecForCatalog(stale, { ...catalog, defaultSpec: stale }).y).toEqual([{ metric: 'output', axis: 'auto', seriesType: 'auto' }]);
    expect(sanitizeSpecForCatalog(stale, { ...catalog, metrics: [] }).y).toEqual([]);
  });

  it('auto-completes valid fields when switching to scatter, heatmap, or stacked_bar (Show Me)', () => {
    const richCatalog: ExplorerCatalogData = {
      ...catalog,
      dimensions: [option('date'), option('product')],
      seriesBy: [option('none'), option('month'), option('product'), option('cost_component')],
      metrics: [
        { ...option('good_qty'), requiresPrice: false, unitSensitive: true, unit: '' },
        { ...option('defect_rate'), requiresPrice: false, unitSensitive: true, unit: '%' },
        { ...option('total_cost'), requiresPrice: true, unitSensitive: false, unit: '¥' },
      ],
      chartTypes: [option('bar'), option('scatter'), option('heatmap'), option('stacked_bar')],
    };
    const singleMetricSpec = applySpecPatch(base, {
      x: { dimension: 'date', timeGrain: 'day' },
      y: [{ metric: 'good_qty', axis: 'auto', seriesType: 'auto' }],
      seriesBy: 'none',
      includeOthers: true,
      compareMode: 'previous_period',
    });
    const toScatter = smartChartTypePatch(singleMetricSpec, 'scatter', richCatalog);
    expect(toScatter.chartType).toBe('scatter');
    expect(toScatter.y?.map(m => m.metric)).toEqual(['good_qty', 'defect_rate']);
    expect(toScatter.x?.dimension).toBe('product');
    expect(toScatter.includeOthers).toBe(false);
    expect(toScatter.compareMode).toBe('none');

    const toHeatmap = smartChartTypePatch(singleMetricSpec, 'heatmap', richCatalog);
    expect(toHeatmap.chartType).toBe('heatmap');
    expect(toHeatmap.seriesBy).toBe('product');

    const rateOnly = applySpecPatch(singleMetricSpec, { y: [{ metric: 'defect_rate', axis: 'auto', seriesType: 'auto' }] });
    const toStacked = smartChartTypePatch(rateOnly, 'stacked_bar', richCatalog);
    expect(toStacked.seriesBy).toBe('cost_component');
    expect(toStacked.y?.[0].metric).toBe('total_cost');
  });
});
