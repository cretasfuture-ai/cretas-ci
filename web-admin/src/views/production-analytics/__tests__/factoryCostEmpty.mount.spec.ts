import { flushPromises, mount } from '@vue/test-utils';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import ElementPlus from 'element-plus';
import { expect, it, vi } from 'vitest';
import FactoryCostAnalysis from '../FactoryCostAnalysis.vue';

const { pythonFetch, auth } = vi.hoisted(() => ({ pythonFetch: vi.fn(), auth: { factoryId: 'F006' } }));
vi.mock('@/views/production/productionFeedback', () => ({
  useProductionFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn().mockResolvedValue('confirm'),
    alertBox: vi.fn().mockResolvedValue('confirm'),
    promptBox: vi.fn().mockResolvedValue({ action: 'confirm', value: '' }),
  }),
}));
vi.mock('@/api/smartbi/common', () => ({ pythonFetch, PYTHON_LLM_TIMEOUT_MS: 300000 }));
vi.mock('@/api/request', () => ({ default: { get: vi.fn().mockResolvedValue({ data: [] }) } }));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => ({ canViewPrice: true }) }));
vi.mock('@/utils/echarts', () => ({
  default: { init: () => ({ setOption: vi.fn(), resize: vi.fn(), dispose: vi.fn() }) },
}));

it('B136 手机明细分别显示设备和其他成本，良品率只按有效批次加权', async () => {
  vi.stubGlobal('innerWidth', 375);
  const totals = {
    batchCount: 5, yieldBatchCount: 2, avgYieldRate: 81.5, totalCost: 100,
    totalMaterialCost: 50, totalLaborCost: 20, totalEquipmentCost: 23, totalOtherCost: 7,
  };
  pythonFetch.mockImplementation(async (path: string) => {
    if (path.includes('/product-cost-compare?')) return { success: true, data: {
      products: [{ ...totals, productTypeId: 'P1', productName: '产品甲', unit: 'kg', costPerUnit: 5, totalActualQty: 20 }],
    } };
    if (path.includes('/cost-structure?')) return { success: true, data: {
      rows: [{ statDate: '2026-11-26', ...totals }], summary: totals,
    } };
    return { success: true, data: null };
  });
  const page = mount(FactoryCostAnalysis, {
    global: { plugins: [ElementPlus], stubs: { ...nuxtPilotStubs, ChartInsightProvider: true } },
  });
  try {
    await flushPromises();
    const card = page.get('.fca-product-card');
    expect(card.findAll('.fca-product-card-meta span').map(span => span.text()))
      .toEqual(expect.arrayContaining(['设备 ¥23', '其他 ¥7']));
    expect(page.get('.fca-kpi-row').text()).toContain('2/5 批有良品率，按这 2 批加权');
    expect(page.get('.fca-kpi-row').text()).not.toContain('按 5 批加权');
  } finally {
    page.unmount();
    vi.unstubAllGlobals();
  }
});

it('B133 切到无生产成本的期间时，不能把上期金额、图表或图下分析留在当前页', async () => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-11-26T12:00:00'));
  const totals = { totalCost: 456, totalMaterialCost: 400, totalLaborCost: 56, batchCount: 2 };
  const periods: string[] = [];
  pythonFetch.mockImplementation(async (path: string) => {
    const url = new URL(path, 'https://fixture.invalid');
    if (url.pathname !== '/api/smartbi/factory/cost-structure') return { success: true, data: null };
    periods.push(url.search);
    const available = url.searchParams.get('endDate') === '2026-11-26';
    return {
      success: true,
      data: available
        ? { rows: [{ statDate: '2026-11-26', ...totals }], summary: totals }
        : { rows: [], summary: null },
    };
  });
  const page = mount(FactoryCostAnalysis, {
    global: { plugins: [ElementPlus], stubs: { ...nuxtPilotStubs, ChartInsightProvider: true } },
  });
  try {
    await flushPromises();
    expect(page.get('.fca-kpi-row').text()).toContain('¥456');
    expect(page.find('.fca-chart-body').exists()).toBe(true);
    expect(page.find('chart-insight-provider-stub').exists()).toBe(true);

    periods.length = 0;
    const picker = page.getComponent({ name: 'CompatDatePicker' });
    const range = ['2026-11-27', '2026-11-27'];
    picker.vm.$emit('update:modelValue', range);
    picker.vm.$emit('change', range);
    await flushPromises();

    expect(periods).toContain('?factory_id=F006&startDate=2026-11-27&endDate=2026-11-27');
    expect(periods).toContain('?factory_id=F006&startDate=2026-11-26&endDate=2026-11-26');
    expect(page.get('.fca-empty-title').text()).toBe('该工厂暂无生产成本数据');
    expect(page.text()).not.toContain('¥456');
    expect(page.find('.fca-kpi-row, .fca-chart-body, chart-insight-provider-stub').exists()).toBe(false);
  } finally {
    page.unmount();
    vi.useRealTimers();
  }
});

it.each([
  [false, '所选期间暂无黑湖成本数据'],
  [true, '所选期间暂无黑湖工单成本和生产领料'],
] as const)('B133 六膳门切换到空期间（有快照 %s）清除黑湖金额、趋势和图下分析', async (hasSnapshot, message) => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-11-26T12:00:00'));
  auth.factoryId = 'LIUSHANMEN';
  const metrics = {
    totalCost: 876, materialCost: 800, laborCost: 76, workOrderCount: 1,
    unitCosts: [], inputByUnit: [], yieldRate: null, issuedMaterialCost: 800,
  };
  const snapshot = {
    sourceSystem: 'blacklake', sourceLabel: '黑湖', costCollectedAt: '2026-11-26T01:00:00Z',
    issueCollectedAt: null, stale: false, permissionMessage: null,
    products: [], workOrders: [], materialIssues: [], summary: null, daily: [],
  };
  const requests: string[] = [];
  pythonFetch.mockImplementation(async (path: string) => {
    requests.push(path);
    const url = new URL(path, 'https://fixture.invalid');
    if (url.pathname === '/api/smartbi/factory/external-production/overview') {
      return { success: true, data: { sourceSystem: 'blacklake' } };
    }
    if (url.pathname !== '/api/smartbi/factory/external-cost') return { success: true, data: null };
    const available = url.searchParams.get('endDate') === '2026-11-26';
    return {
      success: true,
      data: available
        ? { ...snapshot, summary: metrics, daily: [{ ...metrics, costDate: '2026-11-26' }] }
        : hasSnapshot ? snapshot : null,
    };
  });
  const page = mount(FactoryCostAnalysis, {
    global: {
      plugins: [ElementPlus],
      stubs: { ...nuxtPilotStubs, ChartInsightProvider: true, RouterLink: true, BlacklakeCostOverview: true },
    },
  });
  try {
    await flushPromises();
    expect(page.get('.blacklake-cost .kpis').text()).toContain('876.00');
    expect(page.find('.blacklake-cost .cost-chart').exists()).toBe(true);
    expect(page.find('.blacklake-cost chart-insight-provider-stub').exists()).toBe(true);

    requests.length = 0;
    const picker = page.getComponent({ name: 'CompatDatePicker' });
    const range = ['2026-11-27', '2026-11-27'];
    picker.vm.$emit('update:modelValue', range);
    picker.vm.$emit('change', range);
    await flushPromises();

    expect(requests).toEqual([
      '/api/smartbi/factory/external-cost?factory_id=LIUSHANMEN&startDate=2026-11-27&endDate=2026-11-27&configuredSource=true',
    ]);
    expect(page.get('.compat-empty, [role="status"], div').text()).toContain(message);
    expect(page.find('.blacklake-cost').exists()).toBe(hasSnapshot);
    expect(page.text()).not.toContain('876.00');
    expect(page.find('.kpis, .cost-chart, chart-insight-provider-stub, .fca-kpi-row, .fca-chart-body').exists()).toBe(false);
  } finally {
    page.unmount();
    auth.factoryId = 'F006';
    vi.useRealTimers();
  }
});

it('keeps the full catalog, filters both periods, and switches cost dimension and metric', async () => {
  const requests: URL[] = [];
  const totals = { totalCost: 42, totalMaterialCost: 25, totalLaborCost: 10, totalEquipmentCost: 5, totalOtherCost: 2,
    costPerUnit: 7, batchCount: 2, yieldBatchCount: 2, avgYieldRate: 95, unit: 'kg' };
  const products = ['A', 'B', 'C'].map(productTypeId => ({ ...totals, productTypeId, productName: productTypeId }));
  pythonFetch.mockImplementation(async (path: string) => {
    const url = new URL(path, 'https://fixture.invalid');
    requests.push(url);
    const totalCost = url.searchParams.has('productTypeIds') ? 84 : 126;
    if (path.includes('/product-cost-compare?')) return { success: true, data: { products } };
    if (path.includes('/cost-structure?')) return { success: true, data: {
      rows: [{ statDate: '2026-11-26', ...totals }], summary: { ...totals, totalCost },
    } };
    return { success: true, data: null };
  });
  const page = mount(FactoryCostAnalysis, {
    global: { plugins: [ElementPlus], stubs: { ...nuxtPilotStubs, ChartInsightProvider: true, ProductCostStack: true } },
  });
  try {
    await flushPromises();
    expect(page.get('.fca-kpi-row').text()).toContain('¥126');
    requests.length = 0;
    const select = page.getComponent({ name: 'CompatSelect' });
    select.vm.$emit('update:modelValue', ['A', 'C']);
    await flushPromises();
    expect(requests.map(u => u.pathname.split('/').pop())).toEqual([
      'cost-structure', 'yield-trend', 'cost-structure', 'yield-trend',
    ]);
    expect(requests.every(u => u.searchParams.get('productTypeIds') === 'A,C')).toBe(true);
    expect(new Set(requests.map(u => u.searchParams.get('startDate'))).size).toBe(2);
    expect(page.get('.fca-kpi-row').text()).toContain('¥84');
    const [dimension, metric] = page.findAllComponents({ name: 'CompatRadioGroup' });
    dimension.vm.$emit('update:modelValue', 'product');
    metric.vm.$emit('update:modelValue', 'totalCost');
    await flushPromises();
    expect(page.getComponent({ name: 'ProductCostStack' }).props('bars')).toEqual([
      { label: 'A', values: [25, 10, 5, 2] }, { label: 'C', values: [25, 10, 5, 2] },
    ]);
    expect(page.findAllComponents({ name: 'ChartInsightProvider' }).at(-1)?.props('chart').config.series[0].data)
      .toEqual([42, 42]);
    select.vm.$emit('update:modelValue', []);
    await flushPromises();
    expect(requests).toHaveLength(8);
    expect(requests.slice(4).every(u => !u.searchParams.has('productTypeIds'))).toBe(true);
    expect(page.getComponent({ name: 'ProductCostStack' }).props('bars')).toHaveLength(3);
    expect(page.get('.fca-kpi-row').text()).toContain('¥126');

    select.vm.$emit('update:modelValue', ['A', 'C']);
    await flushPromises();
    products.pop();
    const picker = page.getComponent({ name: 'CompatDatePicker' });
    const period = ['2026-12-01', '2026-12-20'];
    picker.vm.$emit('update:modelValue', period);
    picker.vm.$emit('change', period);
    await flushPromises();
    expect(page.getComponent({ name: 'CompatSelect' }).props('modelValue')).toEqual(['A']);
    expect(requests.slice(-4).map(u => u.searchParams.get('productTypeIds'))).toEqual(['A', 'A', 'A', 'A']);
    expect(page.getComponent({ name: 'ProductCostStack' }).props('bars')).toHaveLength(1);
  } finally {
    page.unmount();
  }
});
