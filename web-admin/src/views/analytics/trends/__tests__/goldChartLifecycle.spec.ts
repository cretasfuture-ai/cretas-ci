import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { ref } from 'vue';
import { afterEach, expect, it, vi } from 'vitest';
import TrendsPage from '../index.vue';

const { getDailyTrend } = vi.hoisted(() => ({ getDailyTrend: vi.fn() }));
const gateOpen = ref(false);
const createChart = (element: HTMLElement) => ({
  element, setOption: vi.fn(), resize: vi.fn(), dispose: vi.fn(),
});
const charts: ReturnType<typeof createChart>[] = [];
vi.mock('@/utils/echarts', () => ({
  default: {
    init(element: HTMLElement) {
      const chart = createChart(element);
      if (element.id === 'gold-revenue-chart') charts.push(chart);
      return chart;
    },
  },
}));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'POS', factoryType: 'RESTAURANT' }) }));
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => ({ canViewPrice: true }) }));
vi.mock('@/composables/useCapability', () => ({ useCapability: () => ({ fetchCapability: vi.fn() }) }));
vi.mock('@/composables/useChartInsight', () => ({ useChartInsight: () => ({ insight: ref(null), loading: ref(false) }) }));
vi.mock('@/api/request', () => ({ get: vi.fn(async () => ({ data: {} })) }));
vi.mock('@/api/smartbi/dataRange', () => ({ getGoldDataRange: vi.fn(async () => null) }));
vi.mock('@/api/smartbi/gold', () => ({ getDailyTrend }));
vi.mock('@/api/smartbi/common', () => ({ PYTHON_LLM_TIMEOUT_MS: 1000, pythonFetch: vi.fn(async () => ({})) }));
import { nuxtPilotStubs } from '@/components/compat/testStubs';
vi.mock('@/views/analytics/analyticsFeedback', () => ({
  useAnalyticsFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn(),
    alertBox: vi.fn(),
    promptBox: vi.fn(),
  }),
}));
vi.mock('@/views/smart-bi/components/ChartInsight.vue', () => ({ default: {} }));

let page: VueWrapper | undefined;
async function render(amountsHidden = false) {
  const points = [null, 0, 23].map((revenue, i) => ({
    date: '2026-01-0' + (5 + i), revenue, billCount: i + 1, avgBillValue: revenue,
  }));
  getDailyTrend.mockResolvedValueOnce({ points, amountsHidden });
  localStorage.setItem('trends.secondMetric.v1', 'bills');
  page = mount(TrendsPage, {
    attachTo: document.body,
    global: {
      directives: { loading: () => undefined },
      stubs: {
        ...nuxtPilotStubs,
        CapabilityGate: { setup: () => ({ gateOpen }), template: '<slot v-if="gateOpen" />' },
        ChartInsight: true, UnlockMoreCTA: true,
        ElCard: { template: '<section><slot name="header" /><slot /></section>' },
        ElRow: { template: '<div><slot /></div>' }, ElCol: { template: '<div><slot /></div>' },
        ElButton: true, ElEmpty: true, ElIcon: true, ElOption: true, ElRadioButton: true,
        ElRadioGroup: { template: `<button id="avg" @click="$emit('update:modelValue', 'avg'); $emit('change', 'avg')" />` },
        CompatRadioGroup: { template: `<button id="avg" @click="$emit('update:modelValue', 'avg'); $emit('change', 'avg')" />` },
        ElSelect: true, ElTag: true,
      },
    },
  });
  await flushPromises();
  expect(getDailyTrend).toHaveBeenCalledTimes(1);
  return page;
}

afterEach(() => {
  page?.unmount();
  page = undefined;
  charts.length = 0;
  gateOpen.value = false;
  getDailyTrend.mockReset();
  localStorage.removeItem('trends.secondMetric.v1');
});

it('renders data received before the gate opens and resizes only the current chart', async () => {
  const wrapper = await render();
  expect(wrapper.find('#gold-revenue-chart').exists()).toBe(false);
  gateOpen.value = true;
  await flushPromises();
  expect(charts).toHaveLength(1);
  const first = charts[0];
  expect(first.element).toBe(wrapper.get('#gold-revenue-chart').element);
  expect(first.setOption.mock.lastCall?.[0].series[0].data).toEqual([null, 0, 23]);
  expect(first.setOption.mock.lastCall?.[0].series[1].data).toEqual([1, 2, 3]);
  await wrapper.get('#avg').trigger('click');
  expect(first.setOption.mock.lastCall?.[0].series[1].data).toEqual([null, 0, 23]);

  gateOpen.value = false;
  await flushPromises();
  expect(first.dispose).toHaveBeenCalledTimes(1);
  gateOpen.value = true;
  await flushPromises();
  expect(charts).toHaveLength(2);
  const second = charts[1];
  expect(second.element).not.toBe(first.element);
  expect(second.setOption.mock.lastCall?.[0].series[1].data).toEqual([null, 0, 23]);
  first.resize.mockClear();
  second.resize.mockClear();
  window.dispatchEvent(new Event('resize'));
  await new Promise(resolve => requestAnimationFrame(resolve));
  expect(first.resize).not.toHaveBeenCalled();
  expect(second.resize).toHaveBeenCalledTimes(1);
  wrapper.unmount();
  page = undefined;
  expect(second.dispose).toHaveBeenCalledTimes(1);
});

it('does not initialize a chart when daily amounts are hidden', async () => {
  gateOpen.value = true;
  const wrapper = await render(true);
  expect(wrapper.get('#gold-revenue-chart').isVisible()).toBe(false);
  expect(charts).toHaveLength(0);
});
