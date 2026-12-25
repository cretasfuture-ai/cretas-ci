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
});
