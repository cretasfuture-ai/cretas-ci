import { nuxtPilotStubs } from '@/components/compat/testStubs';
import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, expect, it, vi } from 'vitest';
import M67YieldCost from '../M67YieldCost.vue';

const get = vi.hoisted(() => vi.fn());
vi.mock('@/views/production/productionFeedback', () => ({
  useProductionFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn().mockResolvedValue('confirm'),
    alertBox: vi.fn().mockResolvedValue('confirm'),
    promptBox: vi.fn().mockResolvedValue({ action: 'confirm', value: '' }),
  }),
}));
vi.mock('@/api/request', () => ({ get }));
vi.mock('vue-router', () => ({ useRoute: () => ({ query: { batchNumber: 'PB' } }) }));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'FACT' }) }));
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => ({ canViewPrice: true }) }));
vi.mock('@/utils/echarts', () => ({ default: { init: () => ({ setOption: vi.fn(), dispose: vi.fn() }) } }));
vi.mock('../ByproductAnalysisPanel.vue', () => ({ default: { template: '<div />' } }));
vi.mock('@/components/smartbi/KPICard.vue', () => ({ default: { template: '<div />' } }));
vi.mock('@/views/smart-bi/components/ChartInsightProvider.vue', () => ({ default: { template: '<div />' } }));

afterEach(() => {
  Reflect.deleteProperty(navigator, 'clipboard');
  vi.clearAllMocks();
});

// Purchase visibility is decided by the batch GET. Finance access stays enabled in both cases.
it.each([
  { revoked: false, fallback: false },
  { revoked: true, fallback: false },
  { revoked: false, fallback: true },
  { revoked: true, fallback: true },
])('renders and copies batch GET data (revoked=$revoked, sources fallback=$fallback)', async ({ revoked, fallback }) => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
  const unitPrice = revoked ? null : 12.34;
  const amount = revoked ? null : 24.68;
  const row = { quantity: 2, unit: 'kg', unitPrice };
  const batch = '/FACT/production/batches/PB';
  get.mockImplementation(async (url: string) => {
    if (url === batch + '/yield-summary') return { success: true, data: {
      batchId: 7, batchNumber: 'PB', steps: [], totalMaterialCost: amount, totalCost: amount,
    } };
    if (url === batch + '/aux-cost-reconcile') return { success: true, data: {
      actualAuxCostTotal: amount, steps: [{ processName: '包装', auxUnitPrice: unitPrice, actualAuxCost: amount }],
    } };
    if (url === batch + '/cost-breakdown') return { success: true, data: {
      priceMasked: revoked,
      rawMaterialDetails: fallback ? [] : [{ ...row, batchNumber: 'RAW', materialName: '原料甲', amount, collectionStatus: 'COLLECTED' }],
      sources: [{ ...row, batchName: 'RAW', cost: amount }],
    } };
    return { success: false };
  });
  const wrapper = mount(M67YieldCost, { global: { plugins: [ElementPlus], stubs: nuxtPilotStubs } });
  try {
    await flushPromises();
    expect(get).toHaveBeenCalledWith(batch + '/cost-breakdown');
    expect(get).toHaveBeenCalledWith(batch + '/aux-cost-reconcile');
    if (revoked) {
      expect(get).not.toHaveBeenCalledWith(expect.stringContaining('cost-analysis/enhanced'));
      expect(wrapper.text()).not.toMatch(/12\.34|24\.68/);
    }
    const audit = wrapper.get('.audit-ledger');
    await audit.get('button').trigger('click');
    expect(writeText).toHaveBeenCalledOnce();
    for (const text of [audit.text(), writeText.mock.calls[0][0]]) {
      expect(text).toContain(fallback ? '上游原料' : '原料甲');
      if (revoked) {
        expect(text).not.toMatch(/12\.34|24\.68/);
        expect(text).toContain('未归集/kg');
      } else {
        expect(text).toContain('¥12.34/kg');
        expect(text).toContain('¥24.68');
      }
    }
  } finally {
    wrapper.unmount();
  }
});
