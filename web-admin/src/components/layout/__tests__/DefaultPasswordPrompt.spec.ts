import { describe, expect, it, vi, beforeEach } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { defineComponent, h } from 'vue';
import { i18n } from '@/i18n';
import { useAuthStore } from '@/store/modules/auth';

const { mockChangePassword, elMessage } = vi.hoisted(() => ({
  mockChangePassword: vi.fn(),
  elMessage: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}));
vi.mock('@/api/auth', () => ({
  changePassword: (...args: unknown[]) => mockChangePassword(...args),
}));
vi.mock('element-plus', () => ({
  ElMessage: elMessage,
}));

import DefaultPasswordPrompt from '../DefaultPasswordPrompt.vue';

const ElDialogStub = defineComponent({
  name: 'ElDialog',
  props: { modelValue: Boolean, title: String },
  emits: ['update:modelValue', 'close'],
  setup(props, { slots }) {
    return () => (props.modelValue
      ? h('div', { 'data-testid': 'default-password-prompt-dialog', 'data-title': props.title }, [
        slots.default?.(),
        slots.footer?.(),
      ])
      : null);
  },
});

const ElInputStub = defineComponent({
  name: 'ElInput',
  props: { modelValue: { type: String, default: '' }, type: String },
  emits: ['update:modelValue'],
  setup(props, { emit, attrs }) {
    return () => h('input', {
      ...attrs,
      type: props.type || 'text',
      value: props.modelValue,
      onInput: (e: Event) => emit('update:modelValue', (e.target as HTMLInputElement).value),
    });
  },
});

const ElButtonStub = defineComponent({
  name: 'ElButton',
  props: { loading: Boolean },
  emits: ['click'],
  setup(_, { slots, emit, attrs }) {
    return () => h('button', { type: 'button', ...attrs, onClick: (e: Event) => emit('click', e) }, slots.default?.());
  },
});

const ElAlertStub = defineComponent({
  name: 'ElAlert',
  props: { title: String },
  setup(props, { attrs }) {
    return () => h('div', { ...attrs, role: 'alert' }, props.title);
  },
});

function mountPrompt(extraProps: Record<string, unknown> = {}) {
  return mount(DefaultPasswordPrompt, {
    props: extraProps,
    global: {
      plugins: [i18n],
      stubs: {
        CompatDialog: ElDialogStub,
        CompatInput: ElInputStub,
        CompatButton: ElButtonStub,
        CompatAlert: ElAlertStub,
        CompatForm: { template: '<form><slot /></form>' },
        CompatFormItem: { template: '<div><slot /></div>' },
        CompatIcon: { template: '<span><slot /></span>' },
      },
    },
  });
}

describe('HR-113 默认初始密码非阻塞登录提示弹窗', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    sessionStorage.clear();
    localStorage.clear();
    vi.clearAllMocks();
  });

  function seedUser(usingDefaultPassword: boolean) {
    const auth = useAuthStore();
    auth.setUser({
      id: 1821,
      username: 'qa1225_hr113_def',
      fullName: '测试员工',
      email: '',
      isActive: true,
      createdAt: '',
      updatedAt: '',
      userType: 'factory',
      factoryUser: { role: 'viewer', factoryId: 'F006', factoryType: 'FACTORY', permissions: [] },
    } as never);
    auth.usingDefaultPassword = usingDefaultPassword;
    auth.defaultPasswordPromptDismissed = false;
    return auth;
  }

  it('自定义密码登录时不弹出改密提示', () => {
    seedUser(false);
    const wrapper = mountPrompt();
    expect(wrapper.find('[data-testid="default-password-prompt-dialog"]').exists()).toBe(false);
  });

  it('默认密码登录时弹出非阻塞提示，点「稍后再说」可关闭且不强制阻断', async () => {
    const auth = seedUser(true);
    const wrapper = mountPrompt();

    expect(wrapper.find('[data-testid="default-password-suggest-view"]').exists()).toBe(true);
    await wrapper.get('[data-testid="default-password-later"]').trigger('click');
    await flushPromises();

    expect(auth.shouldPromptDefaultPassword).toBe(false);
    expect(wrapper.find('[data-testid="default-password-prompt-dialog"]').exists()).toBe(false);
  });

  it('点「去修改」进入改密表单，校验不一致并在提交成功后清除默认密码标记', async () => {
    const auth = seedUser(true);
    mockChangePassword.mockResolvedValue({ success: true, data: null });
    const wrapper = mountPrompt();

    await wrapper.get('[data-testid="default-password-change-now"]').trigger('click');
    await flushPromises();
    expect(wrapper.find('[data-testid="default-password-form-view"]').exists()).toBe(true);

    // 两次密码不一致
    await wrapper.get('[data-testid="change-password-old"]').setValue('123456');
    await wrapper.get('[data-testid="change-password-new"]').setValue('NewPass@2026');
    await wrapper.get('[data-testid="change-password-confirm"]').setValue('Mismatch@2026');
    await wrapper.get('[data-testid="change-password-submit"]').trigger('click');
    expect(wrapper.find('[data-testid="default-password-error"]').exists()).toBe(true);
    expect(mockChangePassword).not.toHaveBeenCalled();

    // 填写一致后提交
    await wrapper.get('[data-testid="change-password-confirm"]').setValue('NewPass@2026');
    await wrapper.get('[data-testid="change-password-submit"]').trigger('click');
    await flushPromises();

    expect(mockChangePassword).toHaveBeenCalledWith({
      oldPassword: '123456',
      newPassword: 'NewPass@2026',
    });
    expect(auth.usingDefaultPassword).toBe(false);
    expect(elMessage.success).toHaveBeenCalledTimes(1);
  });

  it('autoPrompt=false 时不自动弹出默认密码提示，但 manualOpen=true 仍可打开且关闭不影响自动提示状态', async () => {
    const auth = seedUser(true);
    const wrapper = mountPrompt({ autoPrompt: false });

    expect(auth.shouldPromptDefaultPassword).toBe(true);
    expect(wrapper.find('[data-testid="default-password-prompt-dialog"]').exists()).toBe(false);

    await wrapper.setProps({ manualOpen: true });
    await flushPromises();
    expect(wrapper.find('[data-testid="default-password-prompt-dialog"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="default-password-form-view"]').exists()).toBe(true);

    await wrapper.get('[data-testid="change-password-cancel"]').trigger('click');
    await flushPromises();
    expect(wrapper.emitted('update:manualOpen')?.[0]).toEqual([false]);
    expect(auth.shouldPromptDefaultPassword).toBe(true);
  });
});
