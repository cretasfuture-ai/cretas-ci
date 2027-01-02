import { beforeEach, describe, expect, it } from 'vitest';
import type { FactoryChartSpec } from '@/api/smartbi/factoryExplorer';
import {
  buildExplorerCsv, decodeSpecFromUrlParam, deleteSavedView, encodeSpecToUrlParam,
  loadSavedViews, saveNamedView,
} from './explorerSavedViews';

const sampleSpec: FactoryChartSpec = {
  version: 1,
  dataset: 'external_production',
  x: { dimension: 'product', timeGrain: 'day' },
  y: [{ metric: 'good_qty', axis: 'auto', seriesType: 'auto' }],
  seriesBy: 'none',
  chartType: 'bar',
  filters: {
    startDate: '2026-12-01',
    endDate: '2026-12-30',
    unit: 'KG',
    productTypeIds: ['P1'],
    excludeProductTypeIds: ['P9'],
    processNames: [],
    excludeProcessNames: [],
    onlyCosted: false,
  },
  sort: { by: 'y', order: 'desc' },
  topN: 8,
  includeOthers: true,
  compareMode: 'none',
};

describe('explorerSavedViews', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('round-trips a spec through base64url encoding and rejects malformed strings', () => {
    const encoded = encodeSpecToUrlParam(sampleSpec);
    expect(decodeSpecFromUrlParam(encoded)).toEqual(sampleSpec);
    expect(decodeSpecFromUrlParam('')).toBeNull();
    expect(decodeSpecFromUrlParam('not-valid-base64!!!')).toBeNull();
    expect(decodeSpecFromUrlParam(btoa('{"version":2}'))).toBeNull();
  });

  it('saves, deduplicates by name, caps, and deletes views per factory and dataset', () => {
    saveNamedView('F001', 'external_production', '前8含其他', sampleSpec);
    expect(loadSavedViews('F001', 'external_production')).toHaveLength(1);
    expect(loadSavedViews('F002', 'external_production')).toHaveLength(0);

    const updated = saveNamedView('F001', 'external_production', '前8含其他', { ...sampleSpec, topN: 10 });
    expect(updated).toHaveLength(1);
    expect(updated[0].spec.topN).toBe(10);

    const afterDel = deleteSavedView('F001', 'external_production', updated[0].id);
    expect(afterDel).toHaveLength(0);
  });

  it('builds UTF-8 BOM CSV with RFC-4180 escaping', () => {
    const csv = buildExplorerCsv({
      columns: [
        { key: 'name', label: '产品' },
        { key: 'note', label: '备注, 说明' },
        { key: 'qty', label: '良品数' },
      ],
      rows: [
        { name: '猪蹄 "修毛"', note: 'a,b', qty: 1200 },
        { name: '牛腱子', note: null, qty: 0 },
      ],
    });
    expect(csv.startsWith('\uFEFF')).toBe(true);
    expect(csv).toContain('产品,"备注, 说明",良品数');
    expect(csv).toContain('"猪蹄 ""修毛""","a,b",1200');
    expect(csv).toContain('牛腱子,,0');
  });
});
