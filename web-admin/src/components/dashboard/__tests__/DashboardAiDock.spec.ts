import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { i18n } from '@/i18n';

const mockExecuteIntent = vi.fn();
vi.mock('@/api/smartbi/intent-chat', () => ({
  executeIntent: (...args: unknown[]) => mockExecuteIntent(...args),
}));

vi.mock('@/store/modules/auth', () => ({
  useAuthStore: () => ({
    factoryId: 'F006',
    isPlatform: false,
    isFactoryViewReadOnly: false,
  }),
}));

vi.mock('@/store/modules/app', () => ({
  useAppStore: () => ({
    isMobile: false,
    currentSidebarWidth: 220,
  }),
}));

import DashboardAiDock from '../DashboardAiDock.vue';

describe('DashboardAiDock (/dashboard 底部居中 Gemini 风格浮窗 AI 对话栏)', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.clearAllMocks();
  });

  afterEach(() => {
    document.body.innerHTML = '';
  });

  function mountDock() {
    const container = document.createElement('div');
    document.body.appendChild(container);
    return mount(DashboardAiDock, {
      attachTo: container,
      global: {
        plugins: [i18n],
        stubs: {
          'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
        },
      },
    });
  }

  it('发送问题调用真实 ai-intents/execute，渲染右侧用户气泡与左侧 AI 气泡，点「新对话」清空并重置 sessionId', async () => {
    mockExecuteIntent
      .mockResolvedValueOnce({
        intentRecognized: true,
        status: 'SUCCESS',
        formattedText: '本月共完成 13 个生产批次。',
        message: 'ok',
        sessionId: 'sess-100',
      })
      .mockResolvedValueOnce({
        intentRecognized: true,
        status: 'SUCCESS',
        formattedText: '总产量 270 盒。',
        message: 'ok',
        sessionId: 'sess-100',
      });

    const wrapper = mountDock();

    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').setValue('本月生产了多少批？');
    await wrapper.get('[data-testid="dashboard-ai-dock-send"]').trigger('click');
    await flushPromises();

    expect(mockExecuteIntent).toHaveBeenCalledWith('F006', '本月生产了多少批？', {
      sessionId: undefined,
      mode: 'READ',
    });
    expect(wrapper.findAll('[data-testid="dock-bubble-user"]')).toHaveLength(1);
    expect(wrapper.findAll('[data-testid="dock-bubble-assistant"]')).toHaveLength(1);
    expect(wrapper.get('[data-testid="dock-bubble-assistant"]').text()).toContain('13 个生产批次');

    // 第二轮保留 sessionId
    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').setValue('产量呢？');
    await wrapper.get('[data-testid="dashboard-ai-dock-send"]').trigger('click');
    await flushPromises();
    expect(mockExecuteIntent).toHaveBeenLastCalledWith('F006', '产量呢？', {
      sessionId: 'sess-100',
      mode: 'READ',
    });

    // 点「新对话」清空气泡并重置会话
    await wrapper.get('[data-testid="dashboard-ai-dock-reset"]').trigger('click');
    await flushPromises();
    expect(wrapper.find('[data-testid="dashboard-ai-dock-bubbles"]').exists()).toBe(false);

    // 新对话后再次发送不携带旧 sessionId
    mockExecuteIntent.mockResolvedValueOnce({
      intentRecognized: true,
      status: 'SUCCESS',
      formattedText: '新会话回复',
      message: 'ok',
      sessionId: 'sess-200',
    });
    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').setValue('查今日库存');
    await wrapper.get('[data-testid="dashboard-ai-dock-send"]').trigger('click');
    await flushPromises();
    expect(mockExecuteIntent).toHaveBeenLastCalledWith('F006', '查今日库存', {
      sessionId: undefined,
      mode: 'READ',
    });

    wrapper.unmount();
  });

  it('点击外部区域进入半透明模糊态 (.is-translucent)，点击/聚焦/悬停时恢复不透明', async () => {
    const wrapper = mountDock();
    const dock = wrapper.get('[data-testid="dashboard-ai-dock"]');
    expect(dock.classes()).not.toContain('is-translucent');

    // 点击外部节点
    const outside = document.createElement('div');
    document.body.appendChild(outside);
    outside.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    await flushPromises();
    expect(dock.classes()).toContain('is-translucent');

    // 悬停恢复不透明
    await dock.trigger('mouseenter');
    expect(dock.classes()).not.toContain('is-translucent');

    // 再次点击外部 → 半透明
    outside.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    await flushPromises();
    expect(dock.classes()).toContain('is-translucent');

    // 聚焦输入框恢复不透明
    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').trigger('focus');
    expect(dock.classes()).not.toContain('is-translucent');

    wrapper.unmount();
  });

  it('支持收起和展开气泡面板', async () => {
    mockExecuteIntent.mockResolvedValueOnce({
      intentRecognized: true,
      status: 'SUCCESS',
      formattedText: '库存正常',
      message: 'ok',
    });
    const wrapper = mountDock();

    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').setValue('库存正常吗');
    await wrapper.get('[data-testid="dashboard-ai-dock-send"]').trigger('click');
    await flushPromises();
    expect(wrapper.find('[data-testid="dashboard-ai-dock-bubbles"]').exists()).toBe(true);

    await wrapper.get('[data-testid="dashboard-ai-dock-collapse"]').trigger('click');
    expect(wrapper.find('[data-testid="dashboard-ai-dock-bubbles"]').exists()).toBe(false);

    await wrapper.get('[data-testid="dashboard-ai-dock-expand"]').trigger('click');
    expect(wrapper.find('[data-testid="dashboard-ai-dock-bubbles"]').exists()).toBe(true);

    wrapper.unmount();
  });

  it('渲染 Markdown 加粗与列表、支持 followUps 追问芯片和 chartConfig 图表容器', async () => {
    mockExecuteIntent
      .mockResolvedValueOnce({
        intentRecognized: true,
        status: 'SUCCESS',
        formattedText: '本月工单共 **459 单**：\n- 已完工 420 单\n- 逾期 5 单',
        message: 'ok',
        sessionId: 'sess-chart',
        followUps: [
          { label: '看逾期工单', question: '查询当前逾期生产工单明细', intentCode: 'PRODUCTION_PLAN_OPEN_LIST' },
          { label: '看缺料需求', question: '查询采购需求与待下单缺料', intentCode: 'PURCHASE_REQUIREMENT_QUERY' },
        ],
        resultData: {
          chartConfig: {
            type: 'bar',
            title: '工单状态分布',
            option: {
              xAxis: { type: 'category', data: ['已完工', '进行中'] },
              yAxis: { type: 'value' },
              series: [{ type: 'bar', data: [420, 39] }],
            },
          },
        },
      })
      .mockResolvedValueOnce({
        intentRecognized: true,
        status: 'SUCCESS',
        formattedText: '逾期工单共 5 单。',
        message: 'ok',
        sessionId: 'sess-chart',
      });

    const wrapper = mountDock();
    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').setValue('看看工单进度');
    await wrapper.get('[data-testid="dashboard-ai-dock-send"]').trigger('click');
    await flushPromises();

    const assistant = wrapper.get('[data-testid="dock-bubble-assistant"]');
    expect(assistant.find('strong').text()).toBe('459 单');
    expect(assistant.findAll('li')).toHaveLength(2);
    expect(assistant.find('[data-testid="dock-bubble-chart"]').exists()).toBe(true);

    const chips = assistant.findAll('[data-testid="dock-suggestion-chip"]');
    expect(chips).toHaveLength(2);
    expect(chips[0].text()).toBe('看逾期工单');

    await chips[0].trigger('click');
    await flushPromises();
    expect(mockExecuteIntent).toHaveBeenLastCalledWith('F006', '查询当前逾期生产工单明细', {
      sessionId: 'sess-chart',
      mode: 'READ',
    });

    wrapper.unmount();
  });

  it('显示「咨询 · 只读」徽章，支持本地图表追问改动，并在只读拦截时展示前往操作页按钮', async () => {
    mockExecuteIntent
      .mockResolvedValueOnce({
        intentRecognized: true,
        status: 'SUCCESS',
        formattedText: '已统计各工序产量。',
        message: 'ok',
        sessionId: 'sess-bi',
        resultData: {
          chartConfig: {
            type: 'bar',
            title: '各工序产量',
            biMeta: {
              metric: 'good',
              dimension: '工序',
              unit: 'KG',
              summaryKpis: [{ label: '最高工序', value: '出料 1000 KG', tone: 'good' }],
              canSwitchTypes: ['bar', 'horizontalBar', 'line', 'pie'],
            },
            option: {
              xAxis: { type: 'category', data: ['出料', '切片'] },
              yAxis: { type: 'value', name: 'KG' },
              series: [{ name: '良品量(KG)', type: 'bar', data: [1000, 600] }],
            },
          },
        },
      })
      .mockResolvedValueOnce({
        intentRecognized: true,
        status: 'READ_MODE_WRITE_BLOCKED',
        formattedText: '这是写入操作，请前往操作页执行。',
        message: 'blocked',
        sessionId: 'sess-bi',
        writeNotAllowed: {
          type: 'WRITE_NOT_ALLOWED_HERE',
          intentCode: 'SALES_ORDER_CREATE',
          destination: 'WEB_AI_OPERATE',
        },
      });

    const wrapper = mountDock();
    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').setValue('各工序产量');
    await wrapper.get('[data-testid="dashboard-ai-dock-send"]').trigger('click');
    await flushPromises();

    expect(wrapper.get('[data-testid="dock-mode-badge"]').text()).toContain('只读');
    expect(wrapper.get('[data-testid="bi-chart-kpis"]').text()).toContain('出料 1000 KG');
    expect(mockExecuteIntent).toHaveBeenCalledTimes(1);

    // 对话式改图：本地即时切换，不再请求后端
    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').setValue('改成折线图');
    await wrapper.get('[data-testid="dashboard-ai-dock-send"]').trigger('click');
    await flushPromises();
    expect(mockExecuteIntent).toHaveBeenCalledTimes(1);
    expect(wrapper.findAll('[data-testid="dock-bubble-assistant"]')[1].text()).toContain('折线图');

    // 只读拦截写操作 → 显示前往操作页按钮并跳转到 ?operate=1
    const mockPush = vi.fn();
    wrapper.vm.$.appContext.config.globalProperties.$router = { push: mockPush };
    await wrapper.get('[data-testid="dashboard-ai-dock-input"]').setValue('帮我新建销售订单');
    await wrapper.get('[data-testid="dashboard-ai-dock-send"]').trigger('click');
    await flushPromises();
    expect(mockExecuteIntent).toHaveBeenCalledTimes(2);
    const navBtn = wrapper.get('[data-testid="dock-navigate-operate"]');
    await navBtn.trigger('click');
    expect(mockPush).toHaveBeenCalledWith('/smart-bi/query?operate=1');

    wrapper.unmount();
  });
});
