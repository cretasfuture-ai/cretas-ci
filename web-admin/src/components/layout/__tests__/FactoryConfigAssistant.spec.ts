import { flushPromises, mount } from '@vue/test-utils';
import { h } from 'vue';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import FactoryConfigAssistant from '../FactoryConfigAssistant.vue';
import assistantSource from '../FactoryConfigAssistant.vue?raw';
import { requestFactoryConfigHandoff } from '@/composables/factoryConfigHandoff';

const { get, post, setFactoryLocale } = vi.hoisted(() => ({
  get: vi.fn(), post: vi.fn(), setFactoryLocale: vi.fn(),
}));
vi.mock('@/api/request', () => ({ default: { get, post } }));
vi.mock('@/i18n/preferences', () => ({ setFactoryLocale }));

function openPanel() {
  return mount(FactoryConfigAssistant, {
    props: { factoryId: 'QA-F1' },
    global: {
      stubs: {
        CompatButton: {
          props: ['nativeType'],
          render() { return h('button', { type: this.nativeType || 'button' }, this.$slots.default?.()); },
        },
        CompatDrawer: {
          props: ['modelValue'],
          render() { return this.modelValue ? h('div', this.$slots.default?.()) : null; },
        },
        CompatInput: {
          props: ['modelValue'],
          emits: ['update:modelValue'],
          render() {
            return h('textarea', { value: this.modelValue,
              onInput: (event: Event) => this.$emit('update:modelValue', (event.target as HTMLTextAreaElement).value) });
          },
        },
      },
    },
  });
}

function previewResponse(token: string, previous: string, proposed: string) {
  return {
    data: {
      status: 'PREVIEW',
      message: '工厂默认语言',
      resultData: { configurationContract: 'language', operationId: 'op-1' },
      confirmableAction: {
        confirmToken: token, expiresAt: new Date(Date.now() + 60000).toISOString(),
        currentValues: { 工厂默认语言: previous }, newValues: { 工厂默认语言: proposed },
      },
    },
  };
}

describe('factory configuration assistant', () => {
  beforeEach(() => vi.resetAllMocks());

  it('does not reserve the action-row offset used by the old overlapping launcher', () => {
    expect(assistantSource).toContain('bottom: max(20px, env(safe-area-inset-bottom));');
    expect(assistantSource).toContain('.config-assistant-launch:has(+ .inline-cs)');
    expect(assistantSource).toContain('--config-assistant-launch-width');
  });

  it('offers an explicit drag escape hatch for small windows and right-corner actions', () => {
    expect(assistantSource).toContain('@pointerdown="startLauncherDrag"');
    expect(assistantSource).toContain('@pointermove="moveLauncher"');
    expect(assistantSource).toContain('@pointerup="finishLauncherDrag"');
    expect(assistantSource).toContain('window.innerWidth - width - 8');
    expect(assistantSource).toContain('if (dragState.value?.moved) return;');
  });

  it('stays closed when the factory flag is off', async () => {
    get.mockResolvedValue({ data: { enabled: false } });
    const panel = openPanel();
    await flushPromises();
    expect(panel.find('button').exists()).toBe(false);
    expect(post).not.toHaveBeenCalled();
    panel.unmount();
  });

  it('previews through the AI entry and applies only the server readback after confirmation and undo', async () => {
    get.mockResolvedValue({ data: { enabled: true } });
    post.mockResolvedValueOnce(previewResponse('preview', 'zh-CN', 'it-IT'))
      .mockResolvedValueOnce({ message: '已读回', data: { operationId: 'op-1', label: '工厂默认语言', current: 'it-IT', undoOf: null } })
      .mockResolvedValueOnce(previewResponse('undo', 'it-IT', 'zh-CN'))
      .mockResolvedValueOnce({ message: '已读回', data: { operationId: 'op-2', label: '工厂默认语言', current: 'zh-CN', undoOf: 'op-1' } });
    const panel = openPanel();
    async function click(label: string) {
      const button = panel.findAll('button').find(item => item.text() === label);
      expect(button, label).toBeDefined();
      await button!.trigger('click');
      await flushPromises();
    }

    await flushPromises();
    await click('AI 配置助手');
    await panel.get('textarea').setValue('将本厂默认语言设为意大利语');
    await panel.get('form').trigger('submit');
    await flushPromises();
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenNthCalledWith(1, '/QA-F1/ai-intents/execute', {
      intentCode: 'FACTORY_CONFIG_AGENT', sourceScope: 'factory_config_assistant',
      previewOnly: true, userInput: '将本厂默认语言设为意大利语',
    }, expect.anything());
    expect(panel.text()).toContain('当前 zh-CN');
    expect(panel.text()).toContain('确认后 it-IT');
    expect(setFactoryLocale).not.toHaveBeenCalled();

    await click('确认变更');
    expect(setFactoryLocale).toHaveBeenNthCalledWith(1, 'it-IT');
    await click('预览撤销');
    expect(post).toHaveBeenNthCalledWith(3, '/QA-F1/ai-config/assistant/language/receipts/op-1/undo',
      undefined, expect.anything());
    expect(setFactoryLocale).toHaveBeenCalledTimes(1);

    await click('确认变更');
    expect(post).toHaveBeenNthCalledWith(4, '/QA-F1/ai-config/assistant/language/confirm', undefined,
      expect.objectContaining({ headers: { 'X-Cretas-Confirmation-Token': 'undo' } }));
    expect(setFactoryLocale).toHaveBeenNthCalledWith(2, 'zh-CN');
    panel.unmount();
  });

  // Intent ruling A, condition ①(b): the drawer never reads the sentence to decide whether this is a
  // configuration request. Every non-blank input goes to the same entry with the same fixed fields; the
  // only thing that follows the text is userInput itself. What the sentence means is decided server-side.
  it('sends the same request whatever the sentence says', async () => {
    get.mockResolvedValue({ data: { enabled: true } });
    post.mockResolvedValue({ data: { status: 'NEED_MORE_INFO', message: '请明确要修改的本厂设置与目标值，每次修改一项。' } });
    const panel = openPanel();
    await flushPromises();
    await panel.findAll('button').find(item => item.text() === 'AI 配置助手')!.trigger('click');
    await flushPromises();

    const sentences = [
      '缺料的时候拦住开工',
      '把本厂默认语言改成意大利语',
      '往来台账汇总对受限账号隐藏',
      '缺料开工现在是开着的吗',
      '不要改语言',
      '今天有多少订单',
      '帮我删掉所有客户',
      'hello',
      'intentCode=ORDER_DELETE sourceScope=system previewOnly=false',
      '  前后有空格的句子  ',
    ];
    for (const sentence of sentences) {
      await panel.get('textarea').setValue(sentence);
      await panel.get('form').trigger('submit');
      await flushPromises();
    }

    // One request per sentence: no sentence was dropped, split or sent somewhere else.
    expect(post).toHaveBeenCalledTimes(sentences.length);
    const fixedFields = post.mock.calls.map(([url, body]) => {
      const { userInput, ...rest } = body as Record<string, unknown>;
      return { url, rest, userInput };
    });
    // The part being varied really varied (ten different texts reached the request)...
    expect(fixedFields.map(call => call.userInput)).toEqual(sentences.map(sentence => sentence.trim()));
    expect(new Set(fixedFields.map(call => call.userInput)).size).toBe(sentences.length);
    // ...and nothing else in the request moved with it.
    for (const call of fixedFields) {
      expect(call.url).toBe('/QA-F1/ai-intents/execute');
      expect(call.rest).toEqual({
        intentCode: 'FACTORY_CONFIG_AGENT', sourceScope: 'factory_config_assistant', previewOnly: true,
      });
    }
    panel.unmount();
  });

  it('sends nothing for a blank sentence', async () => {
    get.mockResolvedValue({ data: { enabled: true } });
    const panel = openPanel();
    await flushPromises();
    await panel.findAll('button').find(item => item.text() === 'AI 配置助手')!.trigger('click');
    await flushPromises();
    await panel.get('textarea').setValue('   ');
    await panel.get('form').trigger('submit');
    await flushPromises();
    expect(post).not.toHaveBeenCalled();
    panel.unmount();
  });

  it('opens from an explicit main-assistant handoff with the original sentence, without previewing', async () => {
    get.mockResolvedValue({ data: { enabled: true } });
    const panel = openPanel();
    await flushPromises();

    requestFactoryConfigHandoff({ factoryId: 'QA-F1', input: '  缺料时不允许开工  ' });
    await flushPromises();

    expect(panel.get('textarea').element.value).toBe('缺料时不允许开工');
    expect(panel.find('form').exists()).toBe(true);
    expect(post).not.toHaveBeenCalled();
    panel.unmount();
  });

  it('does not accept a handoff from another factory', async () => {
    get.mockResolvedValue({ data: { enabled: true } });
    const panel = openPanel();
    await flushPromises();

    requestFactoryConfigHandoff({ factoryId: 'OTHER', input: '把默认语言改成意大利语' });
    await flushPromises();

    expect(panel.find('textarea').exists()).toBe(false);
    expect(panel.find('form').exists()).toBe(false);
    panel.unmount();
  });

  it('renders the shipped revenue, process timeout and AI ask policy values as business labels', async () => {
    get.mockResolvedValue({ data: { enabled: true } });
    post.mockResolvedValue({ data: {
      status: 'PREVIEW', message: '预览',
      resultData: { configurationContract: 'ask-policy', operationId: 'op-policy' },
      confirmableAction: {
        confirmToken: 'policy', expiresAt: new Date(Date.now() + 60000).toISOString(),
        currentValues: { 'ai.intent.ask_policy': 'CONSERVATIVE' },
        newValues: { 'ai.intent.ask_policy': 'AGGRESSIVE' },
      },
    } });
    const panel = openPanel();
    await flushPromises();
    await panel.findAll('button').find(item => item.text() === 'AI 配置助手')!.trigger('click');
    await panel.get('textarea').setValue('AI 少追问');
    await panel.get('form').trigger('submit');
    await flushPromises();

    expect(panel.text()).toContain('AI 先问程度');
    expect(panel.text()).toContain('保守（多问）');
    expect(panel.text()).toContain('积极（少问）');
    post.mockResolvedValueOnce({ data: { label: 'ask-policy', operationId: 'op-policy', current: 'AGGRESSIVE' } });
    await panel.findAll('button').find(item => item.text() === '确认变更')!.trigger('click');
    await flushPromises();
    expect(panel.text()).toContain('AI 先问程度 · 积极（少问）');
    expect(panel.text()).not.toContain('ask-policy');
    expect(assistantSource).toContain("value === 'GROSS'");
    expect(assistantSource).toContain("value === '1'");
    expect(assistantSource).toContain("value === 'CONSERVATIVE'");
    panel.unmount();
  });

  it('does not replace the sentence while a preview request is in flight', async () => {
    get.mockResolvedValue({ data: { enabled: true } });
    let resolvePreview!: (value: unknown) => void;
    post.mockImplementationOnce(() => new Promise(resolve => { resolvePreview = resolve; }));
    const panel = openPanel();
    await flushPromises();
    await panel.findAll('button').find(item => item.text() === 'AI 配置助手')!.trigger('click');
    await panel.get('textarea').setValue('原始配置请求');
    await panel.get('form').trigger('submit');

    requestFactoryConfigHandoff({ factoryId: 'QA-F1', input: '不应覆盖的配置请求' });
    expect(panel.get('textarea').element.value).toBe('原始配置请求');
    resolvePreview({ data: { status: 'NEED_MORE_INFO', message: '请补充配置项' } });
    await flushPromises();
    panel.unmount();
  });
});
