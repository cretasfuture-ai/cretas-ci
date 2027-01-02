import { describe, expect, it } from 'vitest';
import type { ExplorerCatalogData, ExplorerQueryData, FactoryChartSpec } from '@/api/smartbi/factoryExplorer';
import { buildExplorerAnalysis, buildExplorerStoryBeats, describeSpecDiff, formatExecutiveBrief } from './explorerChartInsights';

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

  it('excludes __others__ from peak/low ranking while keeping full-total share', () => {
    const queryData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: { ...baseSpec, includeOthers: true },
      xKeys: ['P1', 'P2', 'P3', '__others__'],
      echartsOption: {
        xAxis: { type: 'category', data: ['猪蹄', '牛腱子', '牛肋条', '其他'] },
        series: [{ name: '良品数', type: 'bar', data: [200, 150, 50, 600] }],
      },
    };
    const res = buildExplorerAnalysis(queryData, { ...baseSpec, includeOthers: true }, catalog, 'zh-CN');
    expect(res.kpis[0].rawValue).toBe(1000);
    expect(res.kpis[1].subLabel).toBe('猪蹄');
    expect(res.kpis[2].subLabel).toBe('牛肋条');
    expect(res.kpis[3].rawValue).toBeCloseTo(40, 1);
  });

  it('ignores comparison series in primary totals and emits comparison finding/KPI', () => {
    const timeSpec: FactoryChartSpec = {
      ...baseSpec,
      x: { dimension: 'date', timeGrain: 'day' },
      y: [{ metric: 'good_qty', axis: 'auto', seriesType: 'auto' }],
      compareMode: 'previous_period',
    };
    const queryData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: timeSpec,
      xKeys: ['2026-12-01', '2026-12-02'],
      comparison: {
        mode: 'previous_period',
        startDate: '2026-11-29',
        endDate: '2026-11-30',
        hasData: true,
        currentTotal: 250,
        previousTotal: 200,
        deltaPct: 25,
        currentBuckets: 11,
        previousBuckets: 24,
      },
      echartsOption: {
        xAxis: { type: 'category', data: ['12-01', '12-02'] },
        series: [
          { name: '良品数', type: 'line', data: [100, 150] },
          { name: '良品数 (上一周期)', type: 'line', isComparison: true, data: [80, 120] },
        ],
      },
    };
    const res = buildExplorerAnalysis(queryData, timeSpec, catalog, 'zh-CN');
    expect(res.kpis[0].rawValue).toBe(250);
    expect(res.kpis.some(k => k.id === 'comparison' && k.formattedValue === '+25%' && k.subLabel.includes('11 期 vs 24 期'))).toBe(true);
    expect(res.findings[0].kind).toBe('comparison');
    expect(res.findings[0].text).toContain('25%');
    expect(res.findings[0].text).toContain('11 期 vs 24 期');
    const brief = formatExecutiveBrief(res, '黑湖报工');
    expect(brief).toContain('黑湖报工');
    expect(brief).toContain('25%');
  });

  it('emits scatter peak/low KPIs and findings with xIndex/xKey for guided tour', () => {
    const scatterSpec: FactoryChartSpec = { ...baseSpec, chartType: 'scatter' };
    const queryData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: scatterSpec,
      echartsOption: {
        series: [{
          type: 'scatter',
          data: [
            { name: '猪蹄', xValue: 'P1', value: [500, 95] },
            { name: '牛腱', xValue: 'P2', value: [200, 82] },
          ],
        }],
      },
    };
    const res = buildExplorerAnalysis(queryData, scatterSpec, catalog, 'zh-CN');
    expect(res.kpis.find(k => k.id === 'peak')).toMatchObject({ xIndex: 0, xKey: 'P1', subLabel: '猪蹄' });
    expect(res.kpis.find(k => k.id === 'low')).toMatchObject({ xIndex: 1, xKey: 'P2', subLabel: '牛腱' });
    expect(res.findings.some(f => f.xIndex === 0 && f.xKey === 'P1')).toBe(true);
    expect(res.findings.some(f => f.xIndex === 1 && f.xKey === 'P2')).toBe(true);
    const beats = buildExplorerStoryBeats(queryData, res, scatterSpec, catalog, 'zh-CN');
    expect(beats.length).toBeGreaterThanOrEqual(3);
    expect(beats[0]).toMatchObject({ id: 'peak', xIndex: 0 });
    expect(beats[1]).toMatchObject({ id: 'low', xIndex: 1 });
  });

  it('builds crystal-clear multi-step story beats for category and time-series charts', () => {
    const queryData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: baseSpec,
      xKeys: ['P1', 'P2', 'P3', 'P4'],
      echartsOption: {
        xAxis: { type: 'category', data: ['猪蹄', '牛腱', '牛肋', '猪舌'] },
        series: [{ name: '良品数', type: 'bar', data: [500, 300, 120, 80] }],
      },
    };
    const analysis = buildExplorerAnalysis(queryData, baseSpec, catalog, 'zh-CN');
    const beats = buildExplorerStoryBeats(queryData, analysis, baseSpec, catalog, 'zh-CN');
    expect(beats[0].id).toBe('peak');
    expect(beats[0].xIndex).toBe(0);
    expect(beats[0].caption).toContain('猪蹄');
    expect(beats[0].caption).toContain('均值的 2 倍');
    expect(beats[0].caption).toContain('50%');
    expect(beats[1].id).toBe('runner-up');
    expect(beats[1].xIndex).toBe(1);
    expect(beats[1].caption).toContain('60%');
    expect(beats[2].id).toBe('low');
    expect(beats[2].xIndex).toBe(3);
    expect(beats[2].caption).toContain('猪舌');
    expect(beats.length).toBeLessThanOrEqual(5);

    const timeSpec: FactoryChartSpec = { ...baseSpec, x: { dimension: 'date', timeGrain: 'day' }, y: [{ metric: 'good_qty', axis: 'auto', seriesType: 'auto' }] };
    const tData: ExplorerQueryData = {
      status: 'ok',
      resolvedSpec: timeSpec,
      xKeys: ['2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04'],
      echartsOption: {
        xAxis: { type: 'category', data: ['12-01', '12-02', '12-03', '12-04'] },
        series: [{ name: 'Good', type: 'line', data: [100, 200, 120, 80] }],
      },
    };
    const tEn = buildExplorerStoryBeats(tData, buildExplorerAnalysis(tData, timeSpec, catalog, 'en-US'), timeSpec, catalog, 'en-US');
    expect(tEn[0].caption).toContain('peaked at');
    const tIt = buildExplorerStoryBeats(tData, buildExplorerAnalysis(tData, timeSpec, catalog, 'it-IT'), timeSpec, catalog, 'it-IT');
    expect(tIt[0].caption).toContain('Picco il');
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
