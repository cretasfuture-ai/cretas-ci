/**
 * B526 生产数据分析：产品多选筛选 + B525 本页上下文交给「问 AI」。
 * 真挂载 ProductionAnalysis (外层套真 PageAiChatHost)，数据源 composable 与 echarts 打桩。
 * 验：选产品 → 产品明细表只剩所选、产品柱图只画所选 (notMerge)、提示「其余图是全厂」、
 *     抽屉里的上下文只含所选产品且写明筛选；清空 → 回到全部。阴性：外部来源时不出入口。
 */
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { defineComponent, h, nextTick, ref } from 'vue';
import type { ProductCostItem } from '@/api/smartbi/factoryGold';
import type { AnalysisChartContext } from '@/views/smart-bi/components/analysis/analysisBullets';
import { buildProductionAnalysisAiContexts, dailyOutputSeries, filterProducts } from '../productionAnalysisAiContexts';

const s = vi.hoisted(() => ({
  setOption: vi.fn(),
  reloadTrends: vi.fn(),
  panel: [] as Array<{ pageTitle: string; contexts: AnalysisChartContext[] }>,
  externalData: null as unknown,
}));

const product = (id: string, name: string, qty: number, batches: number): ProductCostItem => ({
  productTypeId: id, productName: name, unit: 'kg', batchCount: batches, totalActualQty: qty, totalGoodQty: qty * 0.9,
  avgYieldRate: 90, totalMaterialCost: null, totalLaborCost: null, totalEquipmentCost: null, totalOtherCost: null,
  totalCost: null, costPerUnit: null,
});
const PRODUCTS = [product('PT-A', '卤猪蹄', 1200, 6), product('PT-B', '酱牛肉', 800, 4), product('PT-C', '鸭脖', 300, 2)];

vi.mock('@/views/production/productionFeedback', () => ({
  useProductionFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn().mockResolvedValue('confirm'),
    alertBox: vi.fn().mockResolvedValue('confirm'),
    promptBox: vi.fn().mockResolvedValue({ action: 'confirm', value: '' }),
  }),
}));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'F006' }) }));
vi.mock('@/api/productionAnalytics', () => ({
  getProductionDashboard: vi.fn().mockResolvedValue({ success: true, data: { kpis: [], dailyTrend: [], byProcess: [] } }),
}));
vi.mock('@/utils/echarts', () => ({
  default: { init: () => ({ setOption: s.setOption, resize: vi.fn(), dispose: vi.fn(), isDisposed: () => false }) },
}));
vi.mock('@/composables/useChartInsight', async () => {
  const { ref: r } = await import('vue');
  return { useChartInsight: () => ({ insight: r(null), loading: r(false) }) };
});
vi.mock('@/composables/useProductionGold', async () => {
  const { ref: r, computed: c } = await import('vue');
  return {
    useProductionDateScope: () => ({
      dateRange: r(['2026-11-01', '2026-11-28']), configuredSource: r(false), initialize: async () => {},
    }),
    useExternalProduction: () => ({ data: r(s.externalData), error: r(''), load: async () => (s.externalData ? 'external' : 'native') }),
    useProductionGold: () => {
      const productData = r<{ products: ProductCostItem[] } | null>(null);
      const yieldData = r(null);
      return {
        loading: r(false), loadError: r(''), costData: r(null), yieldData, productData,
        hasAnyData: c(() => Boolean(productData.value?.products.length)),
        hasYieldTrend: c(() => false), hasProducts: c(() => Boolean(productData.value?.products.length)), hasCostRows: c(() => false),
        reset: () => { productData.value = null; },
        reloadTrends: s.reloadTrends,
        reload: async ({ startDate }: { startDate: string }) => {
          const products = startDate === '2026-11-20'
            ? [product('PT-A', '卤猪蹄', 210, 1), PRODUCTS[1]]
            : startDate === '2026-11-25' ? [PRODUCTS[1]] : PRODUCTS;
          productData.value = { products };
        },
      };
    },
  };
});
vi.mock('@/views/smart-bi/components/analysis/AnalysisChatPanel.vue', async () => {
  const { defineComponent: dc, h: hh } = await import('vue');
  return { default: dc({
    props: { factoryId: String, pageTitle: String, contexts: Array },
    setup(props) {
      return () => {
        s.panel.push({ pageTitle: props.pageTitle as string, contexts: props.contexts as AnalysisChartContext[] });
        return hh('div', { 'data-testid': 'stub-panel' });
      };
    },
  }) };
});

import ProductionAnalysis from '../ProductionAnalysis.vue';
import PageAiChatHost from '@/views/smart-bi/components/analysis/PageAiChatHost.vue';

let w: VueWrapper | null = null;
beforeEach(() => { s.setOption.mockClear(); s.panel.length = 0; s.externalData = null; });
afterEach(() => { w?.unmount(); w = null; document.body.innerHTML = ''; });

const safeSelectMenu = {
  props: ['items', 'modelValue', 'disabled', 'multiple'],
  emits: ['update:modelValue'],
  template: '<select :value="modelValue" :multiple="multiple" :disabled="disabled"><option v-for="item in items" :key="item.value" :value="item.value">{{ item.label }}</option><slot :model-value="modelValue" /></select>',
};
async function mountPage() {
  const Wrapped = defineComponent({ setup: () => () => h(PageAiChatHost, null, { default: () => h(ProductionAnalysis) }) });
  w = mount(Wrapped, {
    global: {
      plugins: [ElementPlus],
      stubs: {
        ...nuxtPilotStubs,
        USelectMenu: safeSelectMenu,
        ChartInsight: true,
        BlacklakeProductionAnalysis: true,
        CompatButton: { emits: ['click'], template: '<button @click="$emit(\'click\')"><slot /></button>' },
        CompatDrawer: { props: ['modelValue'], template: '<div v-if="modelValue"><slot /></div>' },
      },
    },
    attachTo: document.body,
  });
  await flushPromises();
  await new Promise((r) => setTimeout(r, 150)); // renderCharts 的 100ms 防抖
  await flushPromises();
  return w;
}

const tableProducts = () => w!.findAll('.detail-section tbody tr').map((tr) => tr.findAll('td')[1]?.text());
const lastProductBars = () => [...s.setOption.mock.calls].reverse()
  .find(([opt]) => opt.yAxis?.name === '实际产出(kg)');
const lastContexts = () => s.panel[s.panel.length - 1].contexts;

describe('生产数据分析：产品筛选 (B526) + 问 AI 上下文 (B525)', () => {
  it('默认全部产品；选两个 → 表格、柱图、AI 上下文都只剩所选；清空回全部', async () => {
    await mountPage();
    expect(tableProducts()).toEqual(['卤猪蹄', '酱牛肉', '鸭脖']);
    expect(w!.find('[data-testid="product-filter-note"]').exists()).toBe(false);

    const select = w!.findComponent({ name: 'CompatSelect' });
    expect(select.exists()).toBe(true);
    select.vm.$emit('update:modelValue', ['PT-A', 'PT-C']);
    await nextTick();
    await flushPromises();

    expect(tableProducts()).toEqual(['卤猪蹄', '鸭脖']);
    const [opt, notMerge] = lastProductBars()!;
    expect(opt.xAxis.data).toEqual(['PT-A', 'PT-C']);
    expect(opt.series[0].data).toEqual([1200, 300]);
    expect(notMerge).toBe(true);
    expect(w!.get('[data-testid="product-filter-note"]').text()).toContain('全厂合计');

    document.body.querySelector<HTMLButtonElement>('[data-testid="page-ai-toggle"]')!.click();
    await flushPromises();
    const productCtx = lastContexts().find((c) => c.key === 'product')!;
    expect(s.panel[s.panel.length - 1].pageTitle).toBe('生产数据分析');
    expect(productCtx.dataSummary).toContain('卤猪蹄 实际产出 1200.0kg');
    expect(productCtx.dataSummary).toContain('鸭脖');
    expect(productCtx.dataSummary).not.toContain('酱牛肉');
    expect(productCtx.dataScope).toContain('只看所选产品：卤猪蹄、鸭脖');
    expect(s.reloadTrends).toHaveBeenCalledWith({
      startDate: '2026-11-01', endDate: '2026-11-28', productTypeIds: ['PT-A', 'PT-C'],
    });
    for (const key of ['trend', 'yield']) {
      expect(lastContexts().find(c => c.key === key)!.dataScope).toBe(productCtx.dataScope);
    }
    expect(lastContexts().find(c => c.key === 'process')!.dataScope).toContain('产品筛选不作用于此图');

    await w!.get('[data-testid="production-product-filter"] button').trigger('click');
    await flushPromises();
    expect(tableProducts()).toEqual(['卤猪蹄', '酱牛肉', '鸭脖']);
    expect(s.reloadTrends).toHaveBeenLastCalledWith(expect.objectContaining({ productTypeIds: [] }));
    expect(lastProductBars()![0].xAxis.data).toEqual(['PT-A', 'PT-B', 'PT-C']);
    expect(w!.find('[data-testid="product-filter-note"]').exists()).toBe(false);
    expect(lastContexts().find((c) => c.key === 'product')!.dataScope).toContain('全部产品');
  });

  it('切换期间保留仍有产出的选择，全部失效时回到新期间的全部产品', async () => {
    await mountPage();
    w!.getComponent({ name: 'CompatSelect' }).vm.$emit('update:modelValue', ['PT-A', 'PT-C']);
    await w!.get('[data-testid="page-ai-toggle"]').trigger('click');
    const start = w!.get('input[type="date"]');
    await start.setValue('2026-11-20');
    await flushPromises();
    expect(w!.getComponent({ name: 'CompatSelect' }).props('modelValue')).toEqual(['PT-A']);
    expect(tableProducts()).toEqual(['卤猪蹄']);
    expect(w!.get('.detail-section tbody').text()).toContain('210.0');
    await vi.waitFor(() => expect(lastProductBars()![0].series[0].data).toEqual([210]));
    expect(lastContexts().find(c => c.key === 'product')).toMatchObject({
      dataScope: '2026-11-20 至 2026-11-28，只看所选产品：卤猪蹄',
      dataSummary: expect.stringContaining('卤猪蹄 实际产出 210.0kg'),
    });

    await start.setValue('2026-11-25');
    await flushPromises();
    expect(w!.getComponent({ name: 'CompatSelect' }).props('modelValue')).toEqual([]);
    expect(tableProducts()).toEqual(['酱牛肉']);
    await vi.waitFor(() => expect(lastProductBars()![0].xAxis.data).toEqual(['PT-B']));
    expect(lastContexts().find(c => c.key === 'product')!.dataScope).toBe('2026-11-25 至 2026-11-28，全部产品');
  });

  it('阴性：外部 (黑湖) 来源时页面换成黑湖分析，不出产品筛选，也不出本系统「问 AI」入口', async () => {
    s.externalData = { rows: [] };
    await mountPage();
    expect(w!.find('[data-testid="production-product-filter"]').exists()).toBe(false);
    expect(document.body.querySelector('[data-testid="page-ai-toggle"]')).toBeNull();
  });
});

describe('纯函数', () => {
  it('挂载后 200ms 内卸载：延迟的 chart-body 观察不再触发 (避免拆环境后访问 document)', async () => {
    const RO = globalThis.ResizeObserver;
    const observe = vi.fn();
    globalThis.ResizeObserver = class { observe = observe; unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
    const spy = vi.spyOn(document, 'querySelectorAll');
    try {
      const Wrapped = defineComponent({ setup: () => () => h(PageAiChatHost, null, { default: () => h(ProductionAnalysis) }) });
      w = mount(Wrapped, {
        global: {
          plugins: [ElementPlus],
          stubs: {
            ...nuxtPilotStubs,
            USelectMenu: safeSelectMenu,
            ChartInsight: true,
            BlacklakeProductionAnalysis: true,
            CompatButton: { emits: ['click'], template: '<button @click="$emit(\'click\')"><slot /></button>' },
            CompatDrawer: { props: ['modelValue'], template: '<div v-if="modelValue"><slot /></div>' },
          },
        },
        attachTo: document.body,
      });
      w.unmount();
      w = null;
      await new Promise((r) => setTimeout(r, 260));
      expect(spy.mock.calls.filter(([sel]) => sel === '.chart-body')).toHaveLength(0);
      expect(observe).not.toHaveBeenCalled();
    } finally {
      spy.mockRestore();
      globalThis.ResizeObserver = RO;
    }
  });

  it('阳性对照：不卸载时 200ms 后会观察 chart-body', async () => {
    const RO = globalThis.ResizeObserver;
    const observe = vi.fn();
    globalThis.ResizeObserver = class { observe = observe; unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
    try {
      await mountPage();
      await new Promise((r) => setTimeout(r, 100));
      expect(observe).toHaveBeenCalled();
    } finally {
      globalThis.ResizeObserver = RO;
    }
  });

  it('filterProducts：空选择 = 全部；不在本期的 id 不出现', () => {
    expect(filterProducts(PRODUCTS, []).map((p) => p.productTypeId)).toEqual(['PT-A', 'PT-B', 'PT-C']);
    expect(filterProducts(PRODUCTS, ['PT-B', 'GONE']).map((p) => p.productTypeId)).toEqual(['PT-B']);
  });

  it('没数据时如实写「该期暂无数据」，不编 0', () => {
    const ctx = buildProductionAnalysisAiContexts({
      startDate: '2026-11-01', endDate: '2026-11-28', loading: false, kpis: null, trend: null, products: [],
      selectedProductLabels: [], processPie: { unit: null, slices: [], otherUnits: [] },
    });
    expect(ctx.map((c) => c.dataSummary)).toEqual(Array(5).fill('该期暂无数据'));
    expect(ctx.find((c) => c.key === 'product')!.unavailableMetrics).toEqual(['不良数量']);
    const loading = buildProductionAnalysisAiContexts({
      startDate: '2026-11-01', endDate: '2026-11-28', loading: true, kpis: null, trend: null, products: [],
      selectedProductLabels: [], processPie: { unit: null, slices: [], otherUnits: [] },
    });
    expect(loading[0].dataSummary).toBe('正在加载');
  });

  it('良品率为空的批次写「无数据」而不是 0%', () => {
    const p = { ...product('PT-X', '鸡爪', 50, 1), avgYieldRate: null, totalGoodQty: null };
    const ctx = buildProductionAnalysisAiContexts({
      startDate: '2026-11-01', endDate: '2026-11-28', loading: false, kpis: null, trend: null, products: [p],
      selectedProductLabels: [], processPie: { unit: 'kg', slices: [{ name: '切配', value: 20 }], otherUnits: ['盒'] },
    });
    const prod = ctx.find((c) => c.key === 'product')!.dataSummary;
    expect(prod).toContain('良品 未报kg');
    expect(prod).toContain('良品率 无数据');
    expect(ctx.find((c) => c.key === 'process')!.dataSummary).toBe('切配 20kg；盒 单位的产出未计入');
  });
});

it('keeps mixed output units separate without plotting combined good quantities or inventing zeroes', () => {
  const trend = [
    { statDate: '2026-11-01', actualQtyByUnit: { kg: 5, box: 7 }, totalActualQty: null, totalGoodQty: 11, avgYieldRate: 90, batchCount: 2, totalCost: null },
    { statDate: '2026-11-02', actualQtyByUnit: { box: 9 }, totalActualQty: 9, totalGoodQty: 8, avgYieldRate: 89, batchCount: 1, totalCost: null },
  ];
  expect(dailyOutputSeries(trend).output.map(s => s.data)).toEqual([[5, null], [7, 9]]);
  expect(dailyOutputSeries(trend.slice(1)).output.map(s => s.data)).toEqual([[9], [8]]);
  const summary = buildProductionAnalysisAiContexts({
    startDate: '2026-11-01', endDate: '2026-11-02', loading: false, kpis: null, trend, products: [],
    selectedProductLabels: ['A', 'B'], processPie: { unit: null, slices: [], otherUnits: [] },
  }).find(c => c.key === 'trend')!.dataSummary;
  expect(summary).toContain('(kg) 5.0');
  expect(summary).toContain('(box) 7.0');
  expect(summary).not.toContain(' 11.0');
});
