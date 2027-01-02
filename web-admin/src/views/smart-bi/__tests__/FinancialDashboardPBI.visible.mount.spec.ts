/**
 * 财务 PBI 看板子页签整块空白: 内容被包在一个不带指令的裸 <template> 里,
 * Vue 3 把它当原生 <template> 元素, 浏览器不渲染其内容 (#1479 引入)。
 * 也不再有手敲「上传记录编号」的输入框, 旧书签 ?upload_id= 不会自动加载某个上传文件。
 */
import { flushPromises, mount } from '@vue/test-utils';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import ElementPlus from 'element-plus';
import { describe, expect, it, vi } from 'vitest';
import { i18n } from '@/i18n';
import FinancialDashboardPBI from '@/views/smart-bi/FinancialDashboardPBI.vue';
import * as uploads from '@/api/smartbi/upload';

const h = vi.hoisted(() => ({
  canViewPrice: true,
  factoryType: 'FACTORY',
  analyzeChart: vi.fn().mockResolvedValue({ success: true, analysis: '' }),
  get: vi.fn(), batchGenerate: vi.fn(), exportPDF: vi.fn(), exportPPT: vi.fn(), exportExcel: vi.fn(), render: vi.fn(),
}));
vi.mock('@/views/smart-bi/smartBiBFeedback', () => ({
  useSmartBiBFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn(async () => 'confirm'),
    alertBox: vi.fn(async () => 'confirm'),
    promptBox: vi.fn(async () => ({ action: 'confirm', value: '' })),
  }),
}));
vi.mock('@/views/production/productionFeedback', () => ({
  useProductionFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn(),
    alertBox: vi.fn(),
    promptBox: vi.fn(),
  }),
}));
vi.mock('@/api/request', async original => ({ ...(await original<typeof import('@/api/request')>()), get: h.get }));
vi.mock('../SalesAnalysis.vue', () => ({ default: {} }));
vi.mock('@/views/analytics/trends/index.vue', () => ({ default: {} }));
vi.mock('@/views/indicator-center/IndicatorCenterDashboard.vue', () => ({ default: {} }));
vi.mock('../components/analysis/AnalysisChatPanel.vue', () => ({ default: {} }));
vi.mock('../components/analysis/ChartInsights.vue', () => ({ default: {} }));
vi.mock('@/views/smart-bi/smartBiAFeedback', () => ({ useSmartBiAFeedback: () => ({ notify: {} }) }));
vi.mock('@/api/smartbi/factoryOverview', () => ({
  getFactorySalesSummary: async () => ({}), getFactoryFinance: async () => ({}),
  getFactoryTrend: async () => ({}), getFactoryProductionByProduct: async () => [], getFactoryKpi: async () => ({}),
}));
vi.mock('@/api/smartbi/financial-dashboard', async original => ({
  ...(await original<typeof import('@/api/smartbi/financial-dashboard')>()),
  batchGenerate: h.batchGenerate,
  analyzeChart: h.analyzeChart,
  exportPDF: h.exportPDF,
  exportPPT: h.exportPPT,
  exportExcel: h.exportExcel,
}));
vi.mock('@/store/modules/auth', async () => {
  const { reactive } = await import('vue');
  return { useAuthStore: () => reactive({ factoryId: 'F006', factoryType: h.factoryType }) };
});
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => ({ canViewPrice: h.canViewPrice, canWrite: () => false }) }));
vi.mock('vue-router', () => ({ useRoute: () => ({ query: { upload_id: '7' } }), useRouter: () => ({}) }));
vi.mock('@/utils/echarts', () => ({
  default: {
    init: () => {
      const setOption = vi.fn();
      return {
        setOption, dispose: vi.fn(), resize: vi.fn(), on: vi.fn(),
        getDataURL: () => {
          h.render(setOption.mock.lastCall?.[0]);
          return 'image-706';
        },
      };
    },
    getInstanceByDom: () => undefined,
  },
}));

const testStubs = {
  ...nuxtPilotStubs,
  UPopover: {
    props: ['open'],
    template: '<div class="u-popover-stub"><slot /><div v-if="open !== false"><slot name="content" /></div></div>',
  },
  USelectMenu: {
    props: ['items', 'modelValue', 'placeholder', 'ariaLabel', 'disabled', 'portal'],
    emits: ['update:modelValue', 'update:open'],
    data() {
      return { isOpen: false };
    },
    computed: {
      flatItems(): Array<{ value: unknown; label: string }> {
        const list = (this as { items?: unknown[] }).items ?? [];
        return list.flat() as Array<{ value: unknown; label: string }>;
      },
      selectedLabel(): string {
        const mv = (this as { modelValue?: unknown }).modelValue;
        const found = (this as { flatItems: Array<{ value: unknown; label: string }> }).flatItems.find(i => i.value === mv);
        return found ? found.label : String((this as { placeholder?: string }).placeholder ?? '');
      },
    },
    methods: {
      toggle() {
        const self = this as { isOpen: boolean; $emit: (e: string, v: unknown) => void };
        self.isOpen = !self.isOpen;
        self.$emit('update:open', self.isOpen);
      },
      pick(item: { value: unknown }) {
        const self = this as { isOpen: boolean; $emit: (e: string, v: unknown) => void };
        self.$emit('update:modelValue', item.value);
        self.isOpen = false;
        self.$emit('update:open', false);
      },
    },
    template: `
      <div class="u-select-menu-stub" @click="toggle">
        <button type="button" role="combobox" :aria-label="ariaLabel" :aria-expanded="isOpen" :disabled="disabled">{{ selectedLabel }}</button>
        <teleport to="body">
          <div v-if="isOpen" role="listbox">
            <div v-for="item in flatItems" :key="String(item.value)" role="option" @click.stop="pick(item)">{{ item.label }}</div>
          </div>
        </teleport>
      </div>`,
  },
};

describe('FinancialDashboardPBI', () => {
  it('B485: hub ignores upload bookmarks and refreshes merged metrics only for the applied period', async ({ onTestFinished }) => {
    const { default: BusinessAnalysisHub } = await import('../BusinessAnalysisHub.vue');
    const history = vi.spyOn(uploads, 'getUploadHistory');
    const response = (amount: number, amountsHidden = false) => ({ success: true, data: {
      amountsHidden, overview: { kpiCards: [{ key: 'SALES_AMOUNT', rawValue: amount }, { key: 'ORDER_COUNT', rawValue: 2 }] },
    } });
    h.get.mockReset().mockResolvedValue(response(120.015));
    const hub = mount(BusinessAnalysisHub, { global: { plugins: [ElementPlus], stubs: {
      ...testStubs, ChartInsights: true, AnalysisChatPanel: true, FactoryCostAnalysis: true, FinanceAnalysis: true,
      CompatPopover: { template: '<div><slot name="reference"/><slot/></div>' }, PeriodSelector: true,
    } } });
    onTestFinished(() => { hub.unmount(); history.mockRestore(); });
    await flushPromises();
    const view = hub.getComponent(FinancialDashboardPBI);
    const summary = () => view.get('[data-testid="merged-finance"]').text();
    expect(summary()).toContain('120.015');
    expect(summary()).toContain('暂不支持跨文件汇总');
    expect(view.find('[data-testid="financial-upload-select"]').exists()).toBe(false);
    expect(view.find('input[placeholder*="上传记录"]').exists()).toBe(false);
    expect(view.text()).not.toContain('请选择数据源');
    expect(h.get).toHaveBeenCalledTimes(1);
    const apply = async (value: string) => {
      await view.get('[data-testid="period-trigger"]').trigger('click');
      view.getComponent({ name: 'PeriodSelector' }).vm.$emit('update:modelValue', {
        type: 'month', year: 2024, value, allHistory: false,
      });
      await view.get('[data-testid="period-apply"]').trigger('click');
      await flushPromises();
    };
    let finishJanuary!: (value: unknown) => void;
    h.get.mockImplementationOnce(() => new Promise(resolve => { finishJanuary = resolve; }));
    await apply('2024-01');
    expect(summary()).not.toContain('120.015');
    h.get.mockResolvedValueOnce(response(0));
    await apply('2024-02');
    expect(h.get.mock.calls[1][1].signal.aborted).toBe(true);
    expect(h.get.mock.calls[2][1].params).toEqual({ startDate: '2024-02-01', endDate: '2024-02-29' });
    finishJanuary(response(999));
    await flushPromises();
    expect(view.get('[data-testid="merged-finance"] strong').text()).toBe('0');
    expect(summary()).not.toContain('999');
    h.get.mockResolvedValueOnce(response(888, true));
    await apply('2024-03');
    expect(summary()).toContain('当前权限下不显示金额');
    expect(summary()).not.toContain('888');
    h.get.mockResolvedValueOnce({ success: true, data: { overview: { kpiCards: [] } } });
    await apply('2024-04');
    expect(view.get('[data-testid="merged-finance"] strong').text()).toBe('—');
    h.get.mockRejectedValueOnce(new Error('Summary unavailable'));
    await apply('2024-05');
    expect(summary()).toContain('Summary unavailable');
    expect(h.get).toHaveBeenCalledTimes(6);
    for (const [url, config] of h.get.mock.calls) {
      expect(url).toBe('/F006/smart-bi/analysis/sales');
      expect(Object.keys(config.params).sort()).toEqual(['endDate', 'startDate']);
    }
    expect(history).not.toHaveBeenCalled();
    expect(h.batchGenerate).not.toHaveBeenCalled();
  });

  it('B485: restaurant hub keeps the analysis fallback and never requests factory sales or uploads', async ({ onTestFinished }) => {
    h.factoryType = 'RESTAURANT';
    h.get.mockClear();
    const history = vi.spyOn(uploads, 'getUploadHistory');
    onTestFinished(() => { h.factoryType = 'FACTORY'; history.mockRestore(); });
    const view = mount(FinancialDashboardPBI, { props: { mergedMode: true }, global: {
      plugins: [ElementPlus], stubs: { ...testStubs, FinanceAnalysis: true },
    } });
    onTestFinished(() => view.unmount());
    await flushPromises();
    expect(view.get('[role="tab"][data-value="analysis"]').attributes('aria-selected')).toBe('true');
    await view.get('[role="tab"][data-value="dashboard"]').trigger('click');
    await flushPromises();
    expect(view.find('[data-testid="financial-upload-select"]').exists()).toBe(false);
    expect(history).not.toHaveBeenCalled();
    expect(h.get).not.toHaveBeenCalled();
  });

  it('B486 localizes net cash flow without counting the balance or changing the source scale', async () => {
    h.get.mockResolvedValue({ success: true, data: [] });
    const view = mount(FinancialDashboardPBI, { global: { plugins: [ElementPlus], stubs: testStubs } });
    const original = i18n.global.locale.value;
    try {
      await flushPromises();
      const vm = (view.vm.$ as unknown as { setupState: {
        dashboardResponse: unknown;
        buildFinanceChartWithMeta(type: string): unknown;
      } }).setupState;
      for (const [locale, seriesMetric, axis, unit] of [
        ['en-US', 'Net cash flow', '月度现金流 (万)', '万元'],
        ['it-IT', 'Flusso di cassa netto', '月度现金流 (亿元)', '亿元'],
        ['zh-CN', '净现金流', '月度现金流', '元'],
      ] as const) {
        i18n.global.locale.value = locale;
        vm.dashboardResponse = { charts: [{ chartType: 'cashflow_trend', echartsOption: {
          yAxis: [{ name: axis }], series: [{ type: 'bar', data: [-4, 0] }, { type: 'line', data: [30, 30] }],
        } }] };
        expect(vm.buildFinanceChartWithMeta('cashflow_trend')).toMatchObject({
          meta: { seriesMetric, unit }, config: { series: [{ type: 'bar', data: [-4, 0] }] },
        });
      }
    } finally {
      view.unmount();
      i18n.global.locale.value = original;
    }
  });

  it('toolbar is real DOM (not inside a native template), no upload-id box, old ?upload_id is ignored', async () => {
    h.get.mockResolvedValue({ success: true, data: [] });
    const view = mount(FinancialDashboardPBI, { global: { plugins: [ElementPlus], stubs: testStubs } });
    await flushPromises();
    const trigger = view.get('[data-testid="period-trigger"]');
    expect(trigger.element.closest('template')).toBeNull();
    expect(view.find('input[placeholder="上传记录编号"]').exists()).toBe(false);
    expect(view.find('[data-testid="data-source-tag"]').exists()).toBe(false);
    expect(h.batchGenerate).not.toHaveBeenCalled();
    expect(view.text()).not.toContain('请选择数据源');
  });

  it('loads sources without auto-selection and keeps the selected upload when Generate is clicked', async ({ onTestFinished }) => {
    vi.stubGlobal('IntersectionObserver', class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
    onTestFinished(() => {
      vi.unstubAllGlobals();
      localStorage.removeItem('cretas_user');
      for (const id of [705, 706]) localStorage.removeItem(`financial-dashboard-annotations:F006:${id}`);
    });
    localStorage.setItem('cretas_user', JSON.stringify({ factoryId: 'F006' }));
    h.get.mockResolvedValue({ success: true, data: [{
      id: 705, fileName: '财务报表.xlsx', originalFileName: '财务报表.xlsx', sheetName: '利润表',
      tableType: 'FINANCE', rowCount: 12, columnCount: 4, status: 'COMPLETED', createdAt: '2026-12-18T00:00:00Z',
    }, { id: 706, fileName: '另一份.xlsx', originalFileName: '另一份.xlsx', sheetName: '余额表' }] });
    const view = mount(FinancialDashboardPBI, { global: { plugins: [ElementPlus], stubs: testStubs } });
    await flushPromises();
    const sourceSelect = view.get('[data-testid="financial-upload-select"]');
    const label = i18n.global.t('common.ask.sourceSelect');
    expect(sourceSelect.text()).toContain(label);
    expect(sourceSelect.get('[role="combobox"]').attributes('aria-label')).toBe(label);
    await sourceSelect.get('[role="combobox"]').trigger('click');
    await flushPromises();
    expect(document.body.textContent).toContain('财务报表.xlsx · 利润表');
    expect(h.batchGenerate).not.toHaveBeenCalled();
    const option = Array.from(document.querySelectorAll<HTMLElement>('[role="option"]'))
      .find(item => item.textContent?.includes('财务报表.xlsx · 利润表'));
    expect(option).toBeDefined();
    option!.click();
    await flushPromises();
    expect(sourceSelect.text()).toContain('财务报表.xlsx · 利润表');
    const result = {
      success: true, charts: [], availableDimensions: [{ name: '区域', values: ['华东', '华北'] }],
      period: { year: 2026, period_type: 'all', start_month: 1, end_month: 12, label: '全部历史' },
    };
    h.batchGenerate.mockResolvedValue(result);
    const generate = view.findAll('button').find(button => button.text() === '生成看板');
    expect(generate).toBeDefined();
    await generate!.trigger('click');
    await flushPromises();
    expect(h.batchGenerate).toHaveBeenCalledTimes(1);
    expect(h.batchGenerate.mock.calls[0][0].upload_id).toBe(705);
    expect(h.batchGenerate.mock.calls[0][0]).not.toHaveProperty('raw_data');
    expect(sourceSelect.text()).toContain('财务报表.xlsx · 利润表');
    onTestFinished(() => view.unmount());
    await view.get('.slicer-group .slicer-check-tag').trigger('click');
    await flushPromises();
    expect(h.batchGenerate.mock.lastCall![0].filters).toEqual({ 区域: ['华东'] });

    const command = async (label: string, value: string) => {
      const menu = view.findAllComponents({ name: 'CompatDropdown' }).find(item => item.text().includes(label));
      expect(menu).toBeDefined();
      menu!.vm.$emit('command', value);
      await flushPromises();
    };
    h.batchGenerate.mockResolvedValueOnce({ success: false });
    await command('更多', 'demo');
    expect(h.batchGenerate.mock.lastCall![0]).toHaveProperty('raw_data');
    expect.soft(h.batchGenerate.mock.lastCall![0]).not.toHaveProperty('filters');
    expect.soft(view.find('.data-source-tag').exists()).toBe(false);
    await generate!.trigger('click');
    await flushPromises();
    expect.soft(h.batchGenerate.mock.lastCall![0].upload_id).toBe(705);
    expect.soft(h.batchGenerate.mock.lastCall![0].filters).toEqual({ 区域: ['华东'] });

    const dashboard = (view.vm.$ as unknown as { setupState: {
      openAnnotationDialog: (chart: string, x: number, y: number) => void;
      annotationForm: { text: string };
      confirmAnnotation: () => void;
    } }).setupState;
    const annotate = (text: string) => {
      dashboard.openAnnotationDialog('revenue', 20, 30);
      dashboard.annotationForm.text = text;
      dashboard.confirmAnnotation();
    };
    annotate('only-705');
    await sourceSelect.get('[role="combobox"]').trigger('click');
    await flushPromises();
    const second = Array.from(document.querySelectorAll<HTMLElement>('[role="option"]'))
      .find(item => item.textContent?.includes('另一份.xlsx'));
    expect(second).toBeDefined();
    second!.click();
    await flushPromises();
    h.batchGenerate.mockRejectedValueOnce(new Error('offline'));
    const uploadHeadline = { text: '上传摘要', tone: 'neutral' };
    h.batchGenerate.mockResolvedValueOnce({
      ...result, headline: uploadHeadline,
      charts: [{ chartType: 'revenue', title: '收入', success: true, echartsOption: { series: [] } }],
    });
    for (let attempt = 0; attempt < 2; attempt++) {
      await generate!.trigger('click');
      await flushPromises();
      expect(h.batchGenerate.mock.lastCall![0].upload_id).toBe(706);
      expect.soft(h.batchGenerate.mock.lastCall![0]).not.toHaveProperty('filters');
    }
    annotate('only-706');
    h.exportPDF.mockResolvedValueOnce(null);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      await command('导出报告', 'pdf');
      await vi.advanceTimersByTimeAsync(1500);
      expect(h.exportPDF).toHaveBeenCalledWith(expect.objectContaining({ upload_id: 706 }), { isCurrent: expect.any(Function) });
      const graphics = h.render.mock.lastCall![0].graphic;
      expect(graphics.map((item: { style: { text?: string } }) => item.style.text).filter(Boolean))
        .toEqual(['only-706']);

      // Resolve the source switch between chart capture and PDF submission.
      let finishDemo!: () => void;
      h.batchGenerate.mockReturnValueOnce(new Promise(resolve => {
        finishDemo = () => resolve({ ...result, headline: { text: '演示摘要', tone: 'neutral' } });
      }));
      await command('更多', 'demo');
      h.exportPDF.mockResolvedValueOnce(null);
      await command('导出报告', 'pdf');
      await vi.advanceTimersByTimeAsync(300);
      expect(h.exportPDF).toHaveBeenCalledTimes(1);
      finishDemo();
      await flushPromises();
      expect(view.text()).toContain('演示摘要');
      await vi.advanceTimersByTimeAsync(1200);
      expect(h.exportPDF).toHaveBeenNthCalledWith(2, expect.objectContaining({
        upload_id: 706, headline: uploadHeadline, chart_images: { revenue: 'image-706' },
      }), { isCurrent: expect.any(Function) });
    } finally {
      vi.useRealTimers();
    }
  });

  it('exports the last successful period after cancel, while pending, after failure and after replacement', async ({ onTestFinished }) => {
    h.get.mockResolvedValue({ success: true, data: [] });
    const view = mount(FinancialDashboardPBI, { global: {
      plugins: [ElementPlus],
      stubs: { ...testStubs, CompatPopover: { template: '<div><slot name="reference"/><slot/></div>' }, PeriodSelector: true },
    } });
    const downloads: string[] = [];
    vi.stubGlobal('IntersectionObserver', class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      downloads.push(this.download);
    });
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL() { return 'blob:test'; }
      static revokeObjectURL() {}
    });
    onTestFinished(() => {
      view.unmount();
      click.mockRestore();
      vi.unstubAllGlobals();
      vi.useRealTimers();
    });
    await flushPromises();
    const old = { year: 2024, period_type: 'year', start_month: 1, end_month: 12 };
    const next = { year: 2025, period_type: 'month_range', start_month: 7, end_month: 9 };
    const response = (period: typeof old) => ({
      success: true, period: { ...period, label: String(period.year) },
      charts: [{ chartType: 'revenue', title: '收入', success: true, echartsOption: { series: [] } }],
    });
    const selector = view.getComponent({ name: 'PeriodSelector' });
    selector.vm.$emit('update:modelValue', { type: 'year', year: 2024, value: '2024', allHistory: false });
    await view.get('[data-testid="period-apply"]').trigger('click');
    h.batchGenerate.mockResolvedValueOnce(response(old));
    view.findAllComponents({ name: 'CompatDropdown' }).find(menu => menu.text().includes('更多'))!.vm.$emit('command', 'demo');
    await flushPromises();
    expect(h.batchGenerate.mock.lastCall![0]).toMatchObject(old);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const checkExports = async (period: typeof old) => {
      const isQuarter = period.start_month % 3 === 1 && period.end_month === period.start_month + 2;
      const expectedPeriod = isQuarter
        ? { ...period, period_type: 'quarter' }
        : period;
      const suffix = isQuarter
        ? `${period.year}年Q${(period.start_month + 2) / 3}`
        : `${period.year}年`;
      for (const [format, api, filename] of [
        ['pdf', h.exportPDF, `财务分析报告_${suffix}.pdf`],
        ['ppt', h.exportPPT, `财务分析看板_${suffix}.pptx`],
        ['excel', h.exportExcel, `财务分析数据_${suffix}.xlsx`],
      ] as const) {
        api.mockResolvedValueOnce(new Blob());
        view.findAllComponents({ name: 'CompatDropdown' }).find(menu => menu.text().includes('导出报告'))!.vm.$emit('command', format);
        await vi.advanceTimersByTimeAsync(1500);
        expect.soft(api.mock.lastCall![0]).toMatchObject(expectedPeriod);
        expect.soft(downloads.shift()).toBe(filename);
      }
    };
    await view.get('[data-testid="period-trigger"]').trigger('click');
    const chooseQuarter = () => selector.vm.$emit('update:modelValue', {
      type: 'quarter', year: 2025, value: '2025-Q3', allHistory: false,
    });
    chooseQuarter();
    await view.get('.period-popover__footer button').trigger('click');
    await checkExports(old);
    expect(view.get('[data-testid="period-trigger"]').text()).toContain('2024');
    h.batchGenerate.mockResolvedValueOnce(response(old));
    await view.get('[data-testid="period-trigger"]').trigger('click');
    expect(selector.props('modelValue')).toMatchObject({ type: 'year', year: 2024 });
    await view.get('[data-testid="period-apply"]').trigger('click');
    await flushPromises();
    expect(h.batchGenerate.mock.lastCall![0]).toMatchObject(old);
    let fail!: () => void;
    h.batchGenerate.mockReturnValueOnce(new Promise(resolve => {
      fail = () => resolve({ success: false });
    }));
    await view.get('[data-testid="period-trigger"]').trigger('click');
    chooseQuarter();
    await view.get('[data-testid="period-apply"]').trigger('click');
    expect(h.batchGenerate.mock.lastCall![0]).toMatchObject(next);
    await checkExports(old);
    fail();
    await flushPromises();
    await checkExports(old);
    h.batchGenerate.mockResolvedValueOnce(response(next));
    await view.get('[data-testid="period-trigger"]').trigger('click');
    chooseQuarter();
    await view.get('[data-testid="period-apply"]').trigger('click');
    await flushPromises();
    expect(h.batchGenerate.mock.lastCall![0]).toMatchObject(next);
    await checkExports(next);

    // Restricted quantity dashboards omit period. A later draft must not change exports.
    h.batchGenerate.mockResolvedValueOnce({
      success: true, amountsHidden: true, headline: null, findings: null,
      charts: [{ chartType: 'upload_quantities', success: true, amountsHidden: true,
        title: '数量', kpis: [], echartsOption: { series: [] } }],
    });
    selector.vm.$emit('update:modelValue', { type: 'year', year: 2024, value: '2024', allHistory: false });
    await view.get('[data-testid="period-apply"]').trigger('click');
    await flushPromises();
    expect(h.batchGenerate.mock.lastCall![0]).toMatchObject(old);
    chooseQuarter();
    await checkExports(old);
  });

  it.for(['financial', 'quantity'] as const)('leaves %s conclusions for a quantity source without findings', async (mode, { onTestFinished }) => {
    h.canViewPrice = mode === 'financial';
    vi.stubGlobal('IntersectionObserver', class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
    onTestFinished(() => { vi.unstubAllGlobals(); });
    h.analyzeChart.mockClear();
    localStorage.setItem('cretas_user', JSON.stringify({ factoryId: 'F006' }));
    h.get.mockResolvedValue({ success: true, data: [705, 706, 707].map(id => ({
      id, fileName: `来源${id}.xlsx`, originalFileName: `来源${id}.xlsx`,
      sheetName: '明细', tableType: 'FINANCE', status: 'COMPLETED',
    })) });
    const quantity = {
      success: true, amountsHidden: true, findings: null,
      charts: [{ chartType: 'upload_quantities', success: true, amountsHidden: true,
        title: '数量', kpis: [], echartsOption: { series: [{ type: 'bar', data: [12] }] } }],
    };
    let finishAnalysis!: (result: { success: boolean; analysis: string }) => void;
    if (mode === 'financial') {
      h.analyzeChart.mockImplementationOnce(() => new Promise(resolve => { finishAnalysis = resolve; }));
      h.batchGenerate.mockResolvedValueOnce({ success: true, findings: { good: ['预算达标'], attention: [], suggestions: [] }, charts: [{
        ...quantity.charts[0], chartType: 'budget_achievement', amountsHidden: false, analysisContext: '预算',
      }] });
    } else {
      h.batchGenerate.mockResolvedValueOnce({ ...quantity, findings: { good: ['数量为12件'], attention: [], suggestions: [] } });
    }
    h.batchGenerate.mockResolvedValueOnce(quantity);
    h.batchGenerate.mockResolvedValueOnce({ ...quantity, headline: null, charts: [], unavailableCharts: [] });
    const view = mount(FinancialDashboardPBI, { global: { plugins: [ElementPlus], stubs: testStubs } });
    onTestFinished(() => {
      view.unmount();
      h.canViewPrice = true;
      localStorage.removeItem('cretas_user');
    });
    const click = async (label: string) => {
      await view.findAll('button').find(button => button.text() === label)!.trigger('click');
      await flushPromises();
    };
    const load = async (id: number) => {
      await view.get('[data-testid="financial-upload-select"] [role="combobox"]').trigger('click');
      await flushPromises();
      Array.from(document.querySelectorAll<HTMLElement>('[role="option"]'))
        .find(item => item.textContent?.includes(`来源${id}.xlsx`))!.click();
      await flushPromises();
      await click('生成看板');
      expect(h.batchGenerate.mock.lastCall![0].upload_id).toBe(id);
    };
    await flushPromises();
    await load(705);
    await click('分析结论与建议');
    const originalLocale = i18n.global.locale.value;
    try {
      for (const [locale, source, hint] of [
        ['en-US', 'Calculated from the table data.', 'AI summary'],
        ['it-IT', 'Calcolato dai dati della tabella.', 'riepilogo IA'],
      ] as const) {
        i18n.global.locale.value = locale;
        await flushPromises();
        if (mode === 'quantity') {
          expect.soft(view.get('.findings__source').text()).toBe(source);
        } else {
          expect.soft(view.get('.findings__source').text()).toContain(hint);
        }
      }
    } finally {
      i18n.global.locale.value = originalLocale;
      await flushPromises();
    }
    if (mode === 'financial') {
      await click('生成结论');
      expect(view.text()).toContain('请先等待各图表的AI分析完成');
      finishAnalysis({ success: true, analysis: '预算分析' });
      await flushPromises();
      for (const result of ['首次总结', '再次总结']) {
        h.analyzeChart.mockResolvedValueOnce({ success: true, analysis: result });
        await click('重新生成');
        expect(h.analyzeChart).toHaveBeenLastCalledWith({
          chart_type: 'overall_summary', analysis_context: expect.stringContaining('预算分析'),
        });
        expect(view.text()).toContain(result);
      }
      h.analyzeChart.mockClear();
    } else {
      expect(view.get('[data-testid="findings"]').text()).toContain('数量为12件');
      expect.soft(view.get('.dash-content').text()).not.toMatch(/AI|生成结论|重新生成/);
    }
    await load(706);
    expect(view.get('.chart-switcher__group button').attributes('aria-pressed')).toBe('true');
    expect(view.get('.generic-chart-canvas').attributes('aria-label')).toBe('上传数量图表');
    expect(view.text()).not.toMatch(/分析结论与建议|数量为12件|再次总结/);
    await load(707);
    expect(view.get('.smartbi-empty-state').text()).toContain('这份上传表没有可显示的列。');
    expect.soft(view.find('[data-testid="chart-switcher-missing"]').exists()).toBe(false);
    expect.soft(view.text()).not.toMatch(/分析结论与建议|生成 AI 分析|生成结论/);
    expect(view.find('.generic-chart-canvas').exists()).toBe(false);
    expect(h.analyzeChart).not.toHaveBeenCalled();
  });

  it('shows only upload quantities in the switcher and grid without price access', async ({ onTestFinished }) => {
    h.canViewPrice = false;
    h.analyzeChart.mockClear();
    localStorage.setItem('cretas_user', JSON.stringify({ factoryId: 'F006' }));
    vi.stubGlobal('IntersectionObserver', class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
    onTestFinished(() => {
      h.canViewPrice = true;
      localStorage.removeItem('cretas_user');
      vi.unstubAllGlobals();
    });
    h.get.mockResolvedValue({ success: true, data: [{ id: 705, fileName: '数量表.xlsx', originalFileName: '数量表.xlsx',
      sheetName: '数量明细', tableType: 'FINANCE', status: 'COMPLETED' }] });
    h.batchGenerate.mockResolvedValueOnce({
      success: true, amountsHidden: true, headline: null, findings: null,
      charts: [{ chartType: 'upload_quantities', success: true, amountsHidden: true,
        title: '上传表明细（金额按权限不显示）', kpis: [], analysisContext: '',
        tableData: { headers: ['科目', '数量'], rows: [['收入', 100], ['零值', 0], { label: '对象行', values: [12] }] },
        echartsOption: { series: [{ type: 'bar', name: '数量', data: [12] }] } }],
    });
    const view = mount(FinancialDashboardPBI, { global: { plugins: [ElementPlus], stubs: testStubs } });
    onTestFinished(() => view.unmount());
    await flushPromises();
    await view.get('[data-testid="financial-upload-select"] [role="combobox"]').trigger('click');
    await flushPromises();
    Array.from(document.querySelectorAll<HTMLElement>('[role="option"]'))
      .find(item => item.textContent?.includes('数量表.xlsx'))!.click();
    await flushPromises();
    await view.findAll('button').find(button => button.text() === '生成看板')!.trigger('click');
    await flushPromises();
    expect(h.batchGenerate.mock.lastCall![0].upload_id).toBe(705);
    expect(view.findAll('.chart-switcher__group button').map(tab => tab.text())).toEqual(['上传数量']);
    expect(view.get('[data-testid="chart-switcher"]').text()).not.toContain('分析结论与建议');
    expect(view.get('.dash-content').text()).not.toMatch(/生成结论|重新生成|生成 AI 补充/);
    expect(view.get('.chart-switcher__group button').attributes('aria-pressed')).toBe('true');
    expect(view.get('.generic-chart-canvas').attributes('aria-label')).toBe('上传数量图表');
    const originalLocale = i18n.global.locale.value;
    try {
      for (const [locale, label, chartLabel] of [
        ['en-US', 'Uploaded quantities', 'Uploaded quantities chart'],
        ['it-IT', 'Quantità caricate', 'Grafico delle quantità caricate'],
      ] as const) {
        i18n.global.locale.value = locale;
        await flushPromises();
        expect(view.findAll('.chart-switcher__group button').map(tab => tab.text())).toEqual([label]);
        expect(view.get('.generic-chart-canvas').attributes('aria-label')).toBe(chartLabel);
        expect(view.find('.analysis-card-tab').exists()).toBe(false);
      }
    } finally {
      i18n.global.locale.value = originalLocale;
      await flushPromises();
    }
    expect(view.find('[data-testid="chart-switcher-missing"]').exists()).toBe(false);
    expect(h.analyzeChart).not.toHaveBeenCalled();
    expect(view.find('.analysis-card-tab').exists()).toBe(false);
    expect(view.get('.tab-chart-card').text()).not.toContain('AI分析');
    await view.findAll('button').find(button => button.text() === '数据表')!.trigger('click');
    const checkTable = (selector: string) => {
      const rows = view.get(selector).findAll('.chart-data-table tbody tr');
      expect.soft(rows.map(row => row.findAll('td').slice(0, -1).map(cell => cell.text())), selector)
        .toEqual([['收入', '100'], ['零值', '0'], ['对象行', '12']]);
    };
    checkTable('.dash-content');
    view.findAllComponents({ name: 'CompatDropdown' }).find(menu => menu.text().includes('更多'))!.vm.$emit('command', 'view:grid');
    await flushPromises();
    expect(view.findAll('[data-chart-type]').map(card => card.attributes('data-chart-type'))).toEqual(['upload_quantities']);
    expect(view.get('[data-chart-type="upload_quantities"]').text()).not.toContain('AI分析');
    checkTable('[data-chart-type="upload_quantities"]');
  });
  it('disposes the teleported financial chart on factory change without unmounting', async ({ onTestFinished }) => {
    const real = await import('echarts');
    // Keep the real SVG renderer and instance registry for the teleported canvas.
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) }));
    const user = localStorage.getItem('cretas_user');
    localStorage.setItem('cretas_user', JSON.stringify({ factoryId: 'F006' }));
    const charts = (await import('@/utils/echarts')).default;
    const init = vi.spyOn(charts, 'init').mockImplementation(el =>
      real.init(el, undefined, { renderer: 'svg', width: 600, height: 360 }));
    const lookup = vi.spyOn(charts, 'getInstanceByDom').mockImplementation(real.getInstanceByDom);
    const width = vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(600);
    const height = vi.spyOn(Element.prototype, 'clientHeight', 'get').mockReturnValue(360);
    vi.stubGlobal('IntersectionObserver', class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
    h.get.mockResolvedValue({ success: true, data: [] });
    const view = mount(FinancialDashboardPBI, { global: { plugins: [ElementPlus], stubs: testStubs } });
    onTestFinished(() => {
      view.unmount();
      for (const instance of init.mock.results) {
        if (instance.type === 'return' && !instance.value.isDisposed()) instance.value.dispose();
      }
      init.mockRestore();
      lookup.mockRestore();
      width.mockRestore();
      height.mockRestore();
      if (user === null) localStorage.removeItem('cretas_user');
      else localStorage.setItem('cretas_user', user);
      vi.unstubAllGlobals();
    });
    await flushPromises();
    const vm = (view.vm.$ as unknown as { setupState: {
      authStore: { factoryId: string };
      selectUpload(id: number): void;
      generate(): Promise<void>;
      charts: unknown[];
      spotlightChart: string | null;
      chartDomRefs: Map<string, HTMLElement>;
      enterSpotlight(type: string): void;
    } }).setupState;
    const type = 'budget_achievement';
    const loadChart = async (marker: string) => {
      vm.selectUpload(706);
      h.batchGenerate.mockResolvedValueOnce({ success: true, charts: [{
        chartType: type, title: '预算', success: true, echartsOption: {
          animation: false, series: [{ type: 'pie', data: [12] }],
          graphic: { type: 'text', style: { text: marker } },
        },
      }] });
      await vm.generate();
      await flushPromises();
      expect(vm.charts).toHaveLength(1);
      expect(view.find('.generic-chart-canvas').exists()).toBe(true);
    };
    const overlay = () => document.querySelector<HTMLElement>('.spotlight-overlay');
    const focus = async (marker: string) => {
      vm.enterSpotlight(type);
      await flushPromises();
      const canvas = overlay()!.querySelector<HTMLElement>('.spotlight-chart-canvas')!;
      expect(canvas.querySelector('svg')?.textContent).toContain(marker);
      return real.getInstanceByDom(canvas)!;
    };
    const cleared = () => {
      expect(vm.charts).toHaveLength(0);
      expect(vm.spotlightChart).toBeNull();
      expect(overlay()).toBeNull();
      expect(document.body.textContent).not.toContain('A_ONLY_705');
    };
    await loadChart('A_ONLY_705');
    const old = await focus('A_ONLY_705');
    vm.authStore.factoryId = 'B';
    await view.vm.$nextTick();
    cleared();
    expect(old.isDisposed()).toBe(true);
    await flushPromises();
    cleared();
    await loadChart('B_ONLY_705');
    for (const escape of [false, true]) {
      await focus('B_ONLY_705');
      if (escape) overlay()!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      else overlay()!.querySelector('button')!.click();
      await flushPromises();
      expect(overlay()).toBeNull();
      expect(vm.chartDomRefs.get(type) === view.get('.generic-chart-canvas').element).toBe(true);
      expect(view.get('.generic-chart-canvas svg').text()).toContain('B_ONLY_705');
    }
    vm.authStore.factoryId = 'F006';
    await flushPromises();
    cleared();
    await loadChart('A_ONLY_705');
    const before = init.mock.calls.length;
    vm.enterSpotlight(type);
    vm.authStore.factoryId = 'B';
    await flushPromises();
    cleared();
    expect(init.mock.calls).toHaveLength(before);
    await loadChart('B_ONLY_705');
    const last = await focus('B_ONLY_705');
    view.unmount();
    expect(last.isDisposed()).toBe(true);
    expect(overlay()).toBeNull();
  });
  it('isolates factory exports and late responses on the same mounted dashboard', async ({ onTestFinished }) => {
    const api = await vi.importActual<typeof import('@/api/smartbi/financial-dashboard')>('@/api/smartbi/financial-dashboard');
    const common = await import('@/api/smartbi/common');
    const headers = vi.spyOn(common, 'getPythonAuthHeaders').mockResolvedValue({});
    const send = vi.fn().mockResolvedValue({ ok: true, blob: async () => null });
    vi.stubGlobal('fetch', (url: string, init: RequestInit) => String(url).endsWith('/export-pdf')
      ? send(url, init) : Promise.resolve({ ok: true, json: async () => ({}) }));
    vi.stubGlobal('IntersectionObserver', class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
    h.exportPDF.mockImplementation(api.exportPDF);
    h.get.mockResolvedValue({ success: true, data: [] });
    const view = mount(FinancialDashboardPBI, { global: { plugins: [ElementPlus], stubs: testStubs } });
    onTestFinished(() => {
      view.unmount();
      headers.mockRestore();
      h.exportPDF.mockReset();
      vi.useRealTimers();
      vi.unstubAllGlobals();
      for (const key of ['F006:706', 'B:706', 'B:809']) localStorage.removeItem('financial-dashboard-annotations:' + key);
    });
    await flushPromises();
    const vm = (view.vm.$ as unknown as { setupState: {
      authStore: { factoryId: string };
      selectUpload(id: number): void;
      generate(): Promise<void>;
      handleExportPDF(): Promise<void>;
      uploadId: number | null;
      dashboardResponse: unknown;
      openAnnotationDialog(chart: string, x: number, y: number): void;
      annotationForm: { text: string };
      confirmAnnotation(): void;
    } }).setupState;
    const result = (name: string) => ({
      success: true, headline: { text: name + '-summary', tone: 'neutral' },
      charts: [{ chartType: 'revenue', title: name + '-chart', success: true, echartsOption: { series: [] } }],
    });
    const load = async (name: string, id: number) => {
      vm.selectUpload(id);
      h.batchGenerate.mockResolvedValueOnce(result(name));
      await vm.generate();
      vm.openAnnotationDialog('revenue', 20, 30);
      vm.annotationForm.text = name + '-note';
      vm.confirmAnnotation();
    };
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const pdf = async () => {
      const pending = vm.handleExportPDF();
      await vi.advanceTimersByTimeAsync(1500);
      await pending;
    };
    await load('A', 706);
    await pdf();
    expect(send).toHaveBeenCalledTimes(1);
    expect(JSON.parse(send.mock.lastCall![1].body)).toMatchObject({ upload_id: 706, headline: { text: 'A-summary' } });
    expect(JSON.stringify(h.render.mock.lastCall)).toContain('A-note');
    send.mockClear();
    localStorage.setItem('financial-dashboard-annotations:B:706', '{"revenue":[{"text":"B-note","x":20,"y":30}]}');
    vm.authStore.factoryId = 'B';
    await pdf();
    expect(send).not.toHaveBeenCalled();
    expect(vm.uploadId).toBeNull();
    expect(vm.dashboardResponse).toBeNull();
    await load('B', 809);
    await pdf();
    expect(send).toHaveBeenCalledTimes(1);
    expect(JSON.parse(send.mock.lastCall![1].body)).toMatchObject({ upload_id: 809, headline: { text: 'B-summary' } });
    expect(JSON.stringify(h.render.mock.lastCall)).toContain('B-note');
    expect(JSON.stringify(h.render.mock.lastCall)).not.toContain('A-note');
    send.mockClear();

    const progress = vm.handleExportPDF();
    await vi.advanceTimersByTimeAsync(300);
    vm.authStore.factoryId = 'F006';
    await vi.advanceTimersByTimeAsync(1200);
    await progress;
    expect(send).not.toHaveBeenCalled();
    await load('A', 706);
    let release!: () => void;
    headers.mockImplementationOnce(() => new Promise(resolve => { release = () => resolve({}); }));
    const waiting = vm.handleExportPDF();
    await vi.advanceTimersByTimeAsync(650);
    await flushPromises();
    vm.authStore.factoryId = 'B';
    release();
    await vi.advanceTimersByTimeAsync(1200);
    await waiting;
    expect(send).not.toHaveBeenCalled();

    vm.selectUpload(809);
    let finish!: () => void;
    h.batchGenerate.mockReturnValueOnce(new Promise(resolve => { finish = () => resolve(result('late')); }));
    const stale = vm.generate();
    vm.authStore.factoryId = 'F006';
    vm.authStore.factoryId = 'B';
    finish();
    await stale;
    expect(vm.dashboardResponse).toBeNull();
    expect(vm.uploadId).toBeNull();
  });
});
