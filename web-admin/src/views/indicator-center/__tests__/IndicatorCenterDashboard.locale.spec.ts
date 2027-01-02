import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, shallowMount, type VueWrapper } from '@vue/test-utils';
import { reactive } from 'vue';
import Dashboard from '../IndicatorCenterDashboard.vue';
import { getIndicatorValue, listIndicators } from '@/api/indicator';
import { i18n } from '@/i18n';

vi.mock('@/api/indicator', () => ({
  getIndicatorValue: vi.fn(),
  listIndicators: vi.fn(),
  getIndicatorTree: vi.fn(),
}));
const identity = reactive({ factoryId: 'F-TEST', user: { id: 7 }, currentRole: 'factory_super_admin' });
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => identity }));
vi.mock('@/store/modules/permission', () => ({
  usePermissionStore: () => ({ canAccess: () => true }),
}));
vi.mock('vue-router', () => ({ useRoute: () => reactive({ query: {} }), useRouter: () => ({ push: vi.fn() }) }));
vi.mock('@/utils/echarts', () => ({ default: { init: vi.fn() } }));
vi.mock('@/views/indicator-center/indicatorCenterFeedback', () => ({
  useIndicatorCenterFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn(),
    alertBox: vi.fn(),
    promptBox: vi.fn(),
  }),
}));

const mounted: VueWrapper[] = [];
const origLocale = i18n.global.locale.value;

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(listIndicators).mockResolvedValue([] as never);
  vi.mocked(getIndicatorValue).mockResolvedValue({ code: 'X', name: 'X', value: null, alertLevel: null, fromCache: false } as never);
});

afterEach(() => {
  mounted.splice(0).forEach(w => w.unmount());
  i18n.global.locale.value = origLocale;
});

describe('IndicatorCenterDashboard locale switching (B048)', () => {
  it.each([
    ['en-US', 'Indicator center', 'Actual flow period', 'Refresh all'],
    ['it-IT', 'Centro indicatori', 'Periodo del flusso effettivo', 'Aggiorna tutto'],
  ] as const)('renders %s labels without hardcoded Chinese toolbar copy', async (locale, title, period, refresh) => {
    i18n.global.locale.value = locale;
    const wrapper = shallowMount(Dashboard, {
      global: {
        renderStubDefaultSlot: true,
        stubs: {
          IndicatorTreeViewer: { template: '<div />', methods: { loadTree: vi.fn() } },
          IndicatorApplicability: { template: '<div />' },
          ProductProductionResults: { template: '<div />' },
          FinishedBatchEvidence: { template: '<div />' },
        },
      },
    });
    mounted.push(wrapper);
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain(title);
    expect(text).toContain(period);
    expect(text).toContain(refresh);
    for (const leaked of ['实际流统计期间', '指标中心', '刷新全部', '总指标', '数据可用', '缺数', '计算失败']) {
      expect(text).not.toContain(leaked);
    }
  });
});
