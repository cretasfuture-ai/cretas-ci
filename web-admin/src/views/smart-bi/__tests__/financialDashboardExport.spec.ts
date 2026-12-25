import { describe, expect, it, vi } from 'vitest';
import {
  buildExportFilename,
  collectExportChartImages,
  formatExportPeriodLabel,
  parseContentDispositionFilename,
  resolveExportPeriodType,
  withChartAnnotations,
} from '../financialDashboardExport';

it('可见图与导出图保留原图形和完整用户标注', () => {
  const original = { graphic: { type: 'text', style: { text: '原图说明' } } };
  const note = { text: '复核完成', x: 20, y: 30, color: '#123456' };
  const option = withChartAnnotations(original, [note]);
  expect(option.graphic).toEqual([
    original.graphic,
    expect.objectContaining({ type: 'circle', left: '20%', top: '30%', style: expect.objectContaining({ fill: '#123456' }) }),
    expect.objectContaining({ type: 'text', left: '21%', top: '29%', style: expect.objectContaining({ text: '复核完成', fill: '#123456' }) }),
  ]);
  expect(withChartAnnotations(original, [])).toBe(original);
});

describe('导出完整看板，包含当前未挂载的图', () => {
  const charts = [
    { chartType: 'budget_achievement', success: true, echartsOption: { series: [] } },
    { chartType: 'bullet_chart', success: true, echartsOption: { series: [] } },
    { chartType: 'channel_analysis', success: false, echartsOption: {} },
  ];
  it('即使用户在结论页，也收集每张可用图，缺数据图不导出', () => {
    const render = vi.fn(c => `data:image/png;base64,${c.chartType}`);
    expect(collectExportChartImages(charts, render)).toEqual({
      budget_achievement: 'data:image/png;base64,budget_achievement',
      bullet_chart: 'data:image/png;base64,bullet_chart',
    });
    expect(render).toHaveBeenCalledTimes(2);
  });
  it('截图失败不能被当作图表齐全的成功报告', () => {
    expect(() => collectExportChartImages(charts, () => '')).toThrow('无法导出图表');
    expect(() => collectExportChartImages(charts, () => { throw new Error('canvas failed'); })).toThrow('canvas failed');
  });
});

describe('B705 财务导出期间类型、标签与文件名解析', () => {
  it('Q4 (10-12月) 推导 period_type=quarter、period_label=2026年Q4，且回退文件名含 Q4 而非仅年份', () => {
    const q4 = { year: 2026, period_type: 'month_range', start_month: 10, end_month: 12 };
    expect(resolveExportPeriodType(q4)).toBe('quarter');
    expect(formatExportPeriodLabel(q4)).toBe('2026年Q4');
    expect(buildExportFilename('财务分析报告', 'pdf', q4)).toBe('财务分析报告_2026年Q4.pdf');
  });

  it('年度、单月、月区间与全部历史导出文件名准确', () => {
    expect(buildExportFilename('财务分析报告', 'pdf', { year: 2026, period_type: 'year', start_month: 1, end_month: 12 }))
      .toBe('财务分析报告_2026年.pdf');
    expect(buildExportFilename('财务分析报告', 'pdf', { year: 2026, period_type: 'month_range', start_month: 3, end_month: 3 }))
      .toBe('财务分析报告_2026年3月.pdf');
    expect(buildExportFilename('财务分析报告', 'pdf', { year: 2026, period_type: 'month_range', start_month: 1, end_month: 7 }))
      .toBe('财务分析报告_2026年1-7月.pdf');
    expect(buildExportFilename('财务分析报告', 'pdf', { year: 2026, period_type: 'all', start_month: 1, end_month: 12 }))
      .toBe('财务分析报告_全部历史.pdf');
  });

  it('优先解析服务端 Content-Disposition UTF-8 文件名，兼容 ASCII filename', () => {
    const utf8Header = `attachment; filename="report_2026_Q4.pdf"; filename*=UTF-8''${encodeURIComponent('财务分析报告_2026年Q4.pdf')}`;
    expect(parseContentDispositionFilename(utf8Header)).toBe('财务分析报告_2026年Q4.pdf');
    expect(parseContentDispositionFilename('attachment; filename="report_2026_Q4.pdf"')).toBe('report_2026_Q4.pdf');
    expect(parseContentDispositionFilename(null)).toBeNull();
  });
});
