import { describe, expect, it, vi, beforeEach } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import { i18n } from '@/i18n';
import type { BiChartConfig } from '../chartModifier';

const handlers: Record<string, (p: Record<string, unknown>) => void> = {};
const mockSetOption = vi.fn();
const mockGetDataURL = vi.fn(() => 'data:image/png;base64,fake');

vi.mock('@/utils/echarts', () => ({
  default: {
    init: () => ({
      setOption: mockSetOption,
      resize: vi.fn(),
      dispose: vi.fn(),
      on: (event: string, cb: (p: Record<string, unknown>) => void) => { handlers[event] = cb; },
      getDataURL: mockGetDataURL,
    }),
  },
}));

import InteractiveBiChart from '../InteractiveBiChart.vue';

const CFG: BiChartConfig = {
  type: 'bar',
  title: '各工序产量',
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
    drillPromptTemplate: '查看「{name}」工序明细',
    canSwitchTypes: ['bar', 'horizontalBar', 'line', 'pie'],
    unitOptions: [
      {
        unit: 'KG',
        categories: ['出料', '切片'],
        series: [{ name: '良品量(KG)', data: [1000, 600] }],
      },
      {
        unit: '盒',
        categories: ['气调', '包装'],
        series: [{ name: '良品量(盒)', data: [500, 300] }],
      },
    ],
  },
  option: {
    title: { text: '各工序产量（KG）' },
    xAxis: { type: 'category', data: ['出料', '切片'] },
    yAxis: { type: 'value', name: 'KG' },
    series: [{ name: '良品量(KG)', type: 'bar', data: [1000, 600], label: { show: true } }],
  },
};

describe('InteractiveBiChart', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    for (const k of Object.keys(handlers)) delete handlers[k];
  });

  it('renders KPI strip, toolbar, switches chart type and unit, and emits followUp on drill-down', async () => {
    const wrapper = mount(InteractiveBiChart, {
      props: { chartConfig: CFG },
      global: { plugins: [i18n] },
    });
    await flushPromises();

    expect(wrapper.get('[data-testid="bi-chart-kpis"]').text()).toContain('出料 1000 KG');
    expect(wrapper.find('[data-testid="bi-chart-toolbar"]').exists()).toBe(true);

    await wrapper.get('[data-testid="bi-type-line"]').trigger('click');
    await flushPromises();
    const lastOpt = mockSetOption.mock.calls.at(-1)?.[0] as Record<string, any>;
    expect(lastOpt.series[0].type).toBe('line');

    await wrapper.get('[data-testid="bi-unit-盒"]').trigger('click');
    await flushPromises();
    const unitOpt = mockSetOption.mock.calls.at(-1)?.[0] as Record<string, any>;
    expect(unitOpt.xAxis.data).toEqual(['气调', '包装']);

    // Simulate clicking bar/point in ECharts
    handlers.click?.({ name: '气调' });
    await flushPromises();
    expect(wrapper.get('[data-testid="bi-chart-drill-bar"]').text()).toContain('气调');

    await wrapper.get('[data-testid="bi-drill-detail"]').trigger('click');
    expect(wrapper.emitted('followUp')?.[0]).toEqual(['查看「气调」工序明细']);

    // Reset button returns to default state
    await wrapper.get('[data-testid="bi-reset-btn"]').trigger('click');
    await flushPromises();
    const resetOpt = mockSetOption.mock.calls.at(-1)?.[0] as Record<string, any>;
    expect(resetOpt.series[0].type).toBe('bar');
    expect(resetOpt.xAxis.data).toEqual(['出料', '切片']);
  });
});
