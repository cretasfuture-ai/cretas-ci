import { describe, expect, it } from 'vitest';
import {
  buildChartCsv,
  compatibleChartTypes,
  defaultChartViewState,
  parseChartFollowUpCommand,
  transformBiChartOption,
  type BiChartConfig,
} from '../chartModifier';

const SAMPLE_CHART: BiChartConfig = {
  type: 'bar',
  title: '各工序良品产量（KG）',
  biMeta: {
    metric: 'good',
    dimension: '工序',
    unit: 'KG',
    period: '2026-12',
    source: '黑湖报工',
    summaryKpis: [
      { label: '主单位', value: 'KG', tone: 'neutral' },
      { label: '最高工序', value: '出料 1000 KG', tone: 'good' },
    ],
    drillPromptTemplate: '查看「{name}」工序的详细产量',
    canSwitchTypes: ['bar', 'horizontalBar', 'line', 'pie'],
    unitOptions: [
      {
        unit: 'KG',
        title: '各工序良品产量（KG）',
        categories: ['出料', '修毛', '切片', '分装'],
        series: [{ name: '良品量(KG)', data: [1000, 300, 800, 500], color: '#2563eb' }],
      },
      {
        unit: '盒',
        title: '各工序良品产量（盒）',
        categories: ['气调', '贴标'],
        series: [{ name: '良品量(盒)', data: [420, 390], color: '#059669' }],
      },
    ],
  },
  option: {
    title: { text: '各工序良品产量（KG）', subtext: '2026-12 · 黑湖报工' },
    xAxis: { type: 'category', data: ['出料', '修毛', '切片', '分装'] },
    yAxis: { type: 'value', name: 'KG' },
    series: [{
      name: '良品量(KG)',
      type: 'bar',
      data: [1000, 300, 800, 500],
      label: { show: true },
      markLine: { data: [{ type: 'average', name: '均值' }] },
    }],
  },
};

describe('chartModifier', () => {
  it('detects default state and compatible chart types', () => {
    const state = defaultChartViewState(SAMPLE_CHART);
    expect(state.chartType).toBe('bar');
    expect(state.showLabels).toBe(true);
    expect(state.showAvgLine).toBe(true);
    expect(state.activeUnit).toBe('KG');
    expect(compatibleChartTypes(SAMPLE_CHART)).toEqual(['bar', 'horizontalBar', 'line', 'pie']);
  });

  it('transforms sort desc + topN + horizontalBar in lockstep', () => {
    const state = {
      ...defaultChartViewState(SAMPLE_CHART),
      chartType: 'horizontalBar' as const,
      sortMode: 'desc' as const,
      topN: 3 as const,
    };
    const opt = transformBiChartOption(SAMPLE_CHART, state) as Record<string, any>;
    expect(opt.yAxis.type).toBe('category');
    expect(opt.yAxis.data).toEqual(['出料', '切片', '分装']);
    expect(opt.series[0].data.map((d: any) => d.value)).toEqual([1000, 800, 500]);
  });

  it('switches unit cleanly without mixing values', () => {
    const state = { ...defaultChartViewState(SAMPLE_CHART), activeUnit: '盒' };
    const opt = transformBiChartOption(SAMPLE_CHART, state) as Record<string, any>;
    expect(opt.title.text).toContain('盒');
    expect(opt.xAxis.data).toEqual(['气调', '贴标']);
    expect(opt.yAxis.name).toBe('盒');
    expect(opt.series[0].data.map((d: any) => d.value)).toEqual([420, 390]);
  });

  it('switches to pie and dims non-selected categories', () => {
    const state = {
      ...defaultChartViewState(SAMPLE_CHART),
      chartType: 'pie' as const,
      selectedCategory: '出料',
    };
    const opt = transformBiChartOption(SAMPLE_CHART, state) as Record<string, any>;
    expect(opt.series[0].type).toBe('pie');
    const chuliao = opt.series[0].data.find((d: any) => d.name === '出料');
    const xiumao = opt.series[0].data.find((d: any) => d.name === '修毛');
    expect(chuliao.itemStyle.opacity).toBe(1);
    expect(xiumao.itemStyle.opacity).toBeLessThan(0.5);
  });

  it('builds RFC-4180 CSV with BOM for Chinese Excel compatibility', () => {
    const state = { ...defaultChartViewState(SAMPLE_CHART), sortMode: 'asc' as const, topN: 3 as const };
    const csv = buildChartCsv(SAMPLE_CHART, state);
    expect(csv.startsWith('\uFEFF')).toBe(true);
    expect(csv).toContain('工序,良品量(KG)');
    expect(csv).toContain('修毛,300');
  });

  it('parses visual follow-up commands and rejects business questions', () => {
    expect(parseChartFollowUpCommand('改成折线图', SAMPLE_CHART)?.patch.chartType).toBe('line');
    expect(parseChartFollowUpCommand('按降序排只看前5', SAMPLE_CHART)?.patch).toMatchObject({
      sortMode: 'desc',
      topN: 5,
    });
    expect(parseChartFollowUpCommand('切换到盒', SAMPLE_CHART)?.patch.activeUnit).toBe('盒');
    expect(parseChartFollowUpCommand('隐藏均值线', SAMPLE_CHART)?.patch.showAvgLine).toBe(false);
    expect(parseChartFollowUpCommand('重置图表', SAMPLE_CHART)?.patch.chartType).toBe('bar');

    // Business questions MUST return null so they go to backend AI
    expect(parseChartFollowUpCommand('今天产量多少？', SAMPLE_CHART)).toBeNull();
    expect(parseChartFollowUpCommand('为什么修毛产量下降', SAMPLE_CHART)).toBeNull();
    expect(parseChartFollowUpCommand('查看负库存明细', SAMPLE_CHART)).toBeNull();
  });
});
