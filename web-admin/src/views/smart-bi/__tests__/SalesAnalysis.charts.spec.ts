import { flushPromises, mount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import { chartFactRequest } from '../components/chartInsight';
import ChartInsightProvider from '../components/ChartInsightProvider.vue';
import SalesAnalysis from '../SalesAnalysis.vue';

const { get, setOption } = vi.hoisted(() => ({ get: vi.fn(), setOption: vi.fn() }));
vi.mock('@/api/request', () => ({ get, post: vi.fn(), default: {} }));
vi.mock('@/api/smartbi/dataRange', () => ({ getGoldDataRange: async () => null }));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'F006', factoryType: 'FACTORY' }) }));
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => ({ canViewPrice: true }) }));
vi.mock('@/store/modules/app', () => ({ useAppStore: () => ({ theme: 'light' }) }));
vi.mock('../smartBiBFeedback', () => ({ useSmartBiBFeedback: () => ({ notify: {} }) }));
vi.mock('@/utils/echarts', () => ({ default: {
  init: () => ({ setOption, on: vi.fn(), clear: vi.fn(), resize: vi.fn(), dispose: vi.fn() }),
  graphic: { LinearGradient: vi.fn() },
} }));

async function showSales() {
  setOption.mockClear();
  const points = Array.from({ length: 90 }, (_, i) => ({
    date: new Date(Date.UTC(2026, 7, 8 + i)).toISOString().slice(0, 10),
    amount: 1500 + i % 5 * 20,
  }));
  get.mockResolvedValue({ success: true, data: { overview: {
    kpiCards: [{ title: '总营收', rawValue: 141000, unit: '元', trend: 'down', changeRate: -12.34 }],
    charts: {
      sales_trend: { chartType: 'LINE', xaxisField: 'date', yaxisField: 'amount', data: points },
      category_distribution: { chartType: 'PIE', xaxisField: 'category', yaxisField: 'amount', data: [
        { category: '牛肉', amount: 32.5 }, { category: ' ', product_name: '鱼片', amount: 20 },
        { category: null, amount: 3 },
      ] },
    },
  } } });
  const wrapper = mount(SalesAnalysis, { global: {
    stubs: { ...nuxtPilotStubs, ChartInsightProvider: true, CompatTooltip: { template: '<slot />' } },
  } });
  await flushPromises();
  const facts = wrapper.findAllComponents(ChartInsightProvider).map(provider =>
    chartFactRequest(provider.props('chart')!, { canViewFinance: true }, 'F006'));
  const option = (type: string) => setOption.mock.calls.map(([opt]) => opt)
    .find(opt => opt.toolbox && opt.series?.[0].type === type);
  return { wrapper, facts, option };
}

describe('SalesAnalysis charts', () => {
  it('separates the value, readable sparkline and signed change', async () => {
    const { wrapper } = await showSales();
    expect(wrapper.get('.kpi-value').text()).toBe('14.1万');
    expect(wrapper.get('.kpi-value + .kpi-preview-row svg path').attributes('d').split(' L ')).toHaveLength(15);
    expect(wrapper.get('.kpi-preview-row + .kpi-trend.growth-down').text()).toBe('-12.3%');
  });

  it('names the full trend in the facts request and leaves room for the average below the toolbox', async () => {
    const { facts, option } = await showSales();
    expect(facts[0]?.series_metric).toBe('销售额');
    expect(facts[0]?.series_values).toHaveLength(90);
    const line = option('line');
    const label = line.series[0].markLine.data[0].label;
    expect(label.position).toBe('insideEndTop');
    expect(line.grid.top - label.fontSize - 5).toBeGreaterThan(line.toolbox.top + 25);
  });

  it('keeps category names paired with amounts in both the donut and its facts', async () => {
    const { facts, option } = await showSales();
    const labels = ['牛肉', '鱼片', '未分类'];
    expect(option('pie').series[0].data.map((slice: { name: string }) => slice.name)).toEqual(labels);
    expect(facts[1]).toMatchObject({ series_metric: '销售额', series_labels: labels, series_values: [32.5, 20, 3] });
  });
});
