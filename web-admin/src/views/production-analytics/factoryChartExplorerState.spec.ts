import { describe, expect, it } from 'vitest';
import type { ExplorerCatalogData, FactoryChartSpec } from '@/api/smartbi/factoryExplorer';
import { applySpecPatch, diffChangedControls, pushSpecHistory, sanitizeSpecForCatalog } from './factoryChartExplorerState';

const base: FactoryChartSpec = {
  dataset: 'native_production', x: { dimension: 'date', timeGrain: 'week' },
  y: [{ metric: 'output', axis: 'left' }], seriesBy: 'none', chartType: 'bar',
  filters: { startDate: '2026-11-01', unit: 'kg', productTypeIds: ['A'], processNames: ['cut'] },
  sort: { by: 'x', direction: 'asc' }, topN: 10,
};
const option = (id: string) => ({ id, label: id });
const catalog: ExplorerCatalogData = {
  dataset: base.dataset, defaultSpec: base, datasets: [{ ...option(base.dataset), kind: 'production' }],
  dimensions: [option('date')], timeGrains: [option('week')], seriesByOptions: [option('none')],
  metrics: [{ ...option('output'), defaultAxis: 'left', requiresPrice: false, unitSensitive: true, format: 'qty' }],
  products: [option('A')], processes: [option('cut')], units: [{ label: 'kg', value: 'kg', count: 12 }],
  chartTypes: [option('bar')], presets: [],
};

describe('explorer state', () => {
  it('merges nested fields, replaces metrics and honors explicit clears', () => {
    const next = applySpecPatch(base, {
      filters: { unit: null, onlyCosted: false, processNames: [] }, sort: { direction: 'desc' },
      x: { timeGrain: 'day' }, y: [{ metric: 'rate', axis: 'right' }], topN: null,
    });
    expect(next).toEqual({
      ...base, topN: null, x: { dimension: 'date', timeGrain: 'day' }, sort: { by: 'x', direction: 'desc' },
      y: [{ metric: 'rate', axis: 'right' }], filters: {
        startDate: '2026-11-01', unit: null, onlyCosted: false, productTypeIds: ['A'], processNames: [],
      },
    });
    expect(base.filters.unit).toBe('kg');
    expect(applySpecPatch(base, { y: [] }).y).toEqual([]);
    expect(applySpecPatch(base, {})).toEqual(base);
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
    expect(diffChangedControls(base, { ...base, sort: { direction: 'asc', by: 'x' } })).toEqual([]);
    expect(diffChangedControls(base, applySpecPatch(base, {
      dataset: 'external_cost', x: { dimension: 'product' }, y: [], chartType: 'line', seriesBy: 'unit',
      filters: { unit: null, productTypeIds: [], processNames: [], onlyCosted: true },
      sort: { direction: 'desc' }, topN: null,
    }))).toEqual(['dataset', 'x', 'y', 'seriesBy', 'chartType', 'unit', 'sort', 'topN', 'productTypeIds', 'processNames', 'onlyCosted']);
  });

  it('retains valid selections and removes unavailable filters, dimensions and metrics', () => {
    expect(sanitizeSpecForCatalog(base, catalog)).toEqual(base);
    const previous = applySpecPatch(base, {
      dataset: 'external_cost', x: { dimension: 'line', timeGrain: 'month' },
      y: [{ metric: 'cost', axis: 'right' }, ...base.y], seriesBy: 'line', chartType: 'pie',
      filters: { productTypeIds: ['A', 'B'], unit: 'box', processNames: ['old', 'cut'], onlyCosted: true },
      sort: { by: 'cost' },
    });
    expect(sanitizeSpecForCatalog(previous, catalog)).toEqual({ ...base, filters: { ...base.filters, unit: null } });
    expect(previous.y).toHaveLength(2);
  });

  it('does not restore forbidden metrics from stale defaults, even with no replacements', () => {
    const stale = applySpecPatch(base, { y: [{ metric: 'cost', axis: 'right' }] });
    expect(sanitizeSpecForCatalog(stale, { ...catalog, defaultSpec: stale }).y).toEqual(base.y);
    expect(sanitizeSpecForCatalog(stale, { ...catalog, metrics: [] }).y).toEqual([]);
  });
});
