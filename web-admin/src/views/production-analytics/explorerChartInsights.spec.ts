import { describe, expect, it } from 'vitest';
import type { ExplorerCatalogData, ExplorerQueryData, FactoryChartSpec } from '@/api/smartbi/factoryExplorer';
import { buildExplorerAnalysis, describeSpecDiff } from './explorerChartInsights';

const catalog: ExplorerCatalogData = {
  dataset: 'external_production',
  locale: 'zh-CN',
  canViewPrice: true,
  datasets: [{ id: 'external_production', label: '黑湖报工' }],
  dimensions: [{ id: 'date', label: '日期' }, { id: 'product', label: '产品' }],
  timeGrains: [{ id: 'day', label: '日' }, { id: 'week', label: '周' }],
  metrics: [
    { id: 'good_qty', label: '良品数', requiresPrice: false, unitSensitive: true, unit: '' },
    { id: 'defect_rate', label: '不良率', requiresPrice: false, unitSensitive: true, unit: '%' },
    { id: 'total_cost', label: '总成本', requiresPrice: true, unitSensitive: false, unit: '¥' },
  ],
  seriesBy: [{ id: 'none', label: '不拆分' }, { id: 'cost_component', label: '成本构成' }],
  chartTypes: [{ id: 'combo', label: '组合图' }, { id: 'stacked_bar', label: '堆叠柱状图' }, { id: 'scatter', label: '散点图' }],
  units: [{ unit: 'KG', rowCount: 100 }],
  products: [{ code: 'P1', name: 'A' }],
  processes: [],
  presets: [],
  defaultSpec: {
    version: 1, dataset: 'external_production',
    x: { dimension: 'product', timeGrain: 'day' },
    y: [{ metric: 'good_qty', axis: 'auto', seriesType: 'auto' }, { metric: 'defect_rate', axis: 'auto', seriesType: 'auto' }],
    seriesBy: 'none', chartType: 'combo',
    filters: { unit: 'KG', productTypeIds: [], processNames: [], onlyCosted: false },
    sort: { by: 'y', order: 'desc' }, topN: 4,
  },
};

const baseSpec: FactoryChartSpec = catalog.defaultSpec;

describe('explorerChartInsights', () => {
  it('computes categorical KPIs, top-3 Pareto share and secondary metric range', () => {
    const queryData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: baseSpec,
      xKeys: ['P1', 'P2', 'P3', 'P4'],
      echartsOption: {
        xAxis: { type: 'category', data: ['猪蹄', '牛腱子', '牛肋条', '猪舌'] },
        series: [
          { name: '良品数', type: 'bar', data: [500, 300, 100, 100] },
          { name: '不良率', type: 'line', data: [0.5, 1.2, 0.0, 2.5] },
        ],
      },
    };
    const res = buildExplorerAnalysis(queryData, baseSpec, catalog, 'zh-CN');
    expect(res.kpis.map(k => k.id)).toEqual(['main', 'peak', 'low', 'share']);
    expect(res.kpis[0].rawValue).toBe(1000);
    expect(res.kpis[1].subLabel).toBe('猪蹄');
    expect(res.kpis[1].xKey).toBe('P1');
    expect(res.kpis[3].rawValue).toBeCloseTo(90, 1);
    expect(res.headline).toContain('猪蹄');
    expect(res.headline).toContain('90%');
    expect(res.findings.some(f => f.kind === 'secondary' && f.text.includes('2.5%'))).toBe(true);
  });

  it('computes dominant cost component share for stacked cost charts', () => {
    const costSpec: FactoryChartSpec = {
      ...baseSpec,
      seriesBy: 'cost_component',
      chartType: 'stacked_bar',
      y: [{ metric: 'total_cost', axis: 'auto', seriesType: 'auto' }],
    };
    const queryData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: costSpec,
      xKeys: ['P1', 'P2'],
      echartsOption: {
        xAxis: { type: 'category', data: ['A', 'B'] },
        series: [
          { name: '材料成本', type: 'bar', data: [400, 400] },
          { name: '人工成本', type: 'bar', data: [100, 100] },
        ],
      },
    };
    const res = buildExplorerAnalysis(queryData, costSpec, catalog, 'zh-CN');
    expect(res.kpis[0].rawValue).toBe(1000);
    expect(res.findings.some(f => f.kind === 'cost' && f.text.includes('材料成本') && f.text.includes('80%'))).toBe(true);
  });

  it('computes half-period trend delta for time series across locales', () => {
    const timeSpec: FactoryChartSpec = {
      ...baseSpec,
      x: { dimension: 'date', timeGrain: 'day' },
      y: [{ metric: 'good_qty', axis: 'auto', seriesType: 'auto' }],
    };
    const queryData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: timeSpec,
      xKeys: ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04'],
      echartsOption: {
        xAxis: { type: 'category', data: ['12-01', '12-02', '12-03', '12-04'] },
        series: [{ name: 'Good', type: 'line', data: [100, 100, 150, 150] }],
      },
    };
    const en = buildExplorerAnalysis(queryData, timeSpec, catalog, 'en-US');
    expect(en.kpis[3].id).toBe('trend');
    expect(en.kpis[3].rawValue).toBeCloseTo(50, 1);
    const itRes = buildExplorerAnalysis(queryData, timeSpec, catalog, 'it-IT');
    expect(itRes.headline).toContain('Su 4 periodi');
  });

  it('simplifies secondary metric copy when all visible points are flat', () => {
    const queryData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: baseSpec,
      xKeys: ['P1', 'P2', 'P3'],
      echartsOption: {
        xAxis: { type: 'category', data: ['猪蹄', '牛腱子', '猪舌'] },
        series: [
          { name: '良品数', type: 'bar', data: [500, 300, 100] },
          { name: '不良率', type: 'line', data: [0, 0, 0] },
        ],
      },
    };
    const zhSec = buildExplorerAnalysis(queryData, baseSpec, catalog, 'zh-CN').findings.find(f => f.kind === 'secondary')?.text ?? '';
    expect(zhSec).toContain('全部保持在 0%');
    expect(zhSec).not.toContain('至 0%');
    const enSec = buildExplorerAnalysis(queryData, baseSpec, catalog, 'en-US').findings.find(f => f.kind === 'secondary')?.text ?? '';
    expect(enSec).toContain('remains steady at 0%');
    const itSec = buildExplorerAnalysis(queryData, baseSpec, catalog, 'it-IT').findings.find(f => f.kind === 'secondary')?.text ?? '';
    expect(itSec).toContain('rimane stabile a 0%');
  });

  it('describes spec diffs as compact change pills', () => {
    const next: FactoryChartSpec = {
      ...baseSpec,
      x: { dimension: 'date', timeGrain: 'week' },
      topN: 10,
      filters: { ...baseSpec.filters, unit: '盒' },
    };
    const pills = describeSpecDiff(baseSpec, next, catalog, 'zh-CN');
    expect(pills.map(p => p.key)).toEqual(['x', 'grain', 'unit', 'topN']);
  });
});
