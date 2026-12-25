import { flushPromises, mount } from '@vue/test-utils';
import { defineComponent } from 'vue';
import { expect, it, vi } from 'vitest';
import { post } from '@/api/request';
import { i18n } from '@/i18n';
import EmployeeList from '../list.vue';

vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'F006' }) }));
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => ({ canWrite: () => true }) }));
vi.mock('../../hrFeedback', () => ({
  useHrFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn(),
    alertBox: vi.fn(),
    promptBox: vi.fn(),
  }),
}));
vi.mock('@/api/request', () => ({
  get: vi.fn(async (path: string) => ({
    success: true,
    data: path.endsWith('/departments/active') ? [] : { content: [], totalElements: 0 },
  })),
  post: vi.fn(async () => ({ success: true, data: { id: 1 } })),
  put: vi.fn(),
  del: vi.fn(),
}));

const CompatSelectStub = defineComponent({
  name: 'CompatSelect',
  props: ['modelValue', 'placeholder', 'disabled', 'loading'],
  emits: ['update:modelValue', 'change'],
  template: '<div class="compat-select-stub"><slot /></div>',
});

it.each(['123456', 'Example!Pass9'])('allows an initial password of %s', async (password) => {
  vi.clearAllMocks();
  const wrapper = mount(EmployeeList, {
    global: {
      stubs: {
        UCard: { template: '<div><slot name="header" /><slot /></div>' },
        DepartmentSwitcherRow: true,
        CompatButton: {
          props: ['disabled', 'loading'],
          emits: ['click'],
          template: '<button :disabled="disabled || loading" @click="$emit(\'click\', $event)"><slot /></button>',
        },
        CompatInput: {
          props: ['modelValue', 'type', 'placeholder', 'disabled', 'maxlength'],
          emits: ['update:modelValue', 'input'],
          template: '<input :value="modelValue" :type="type || \'text\'" :placeholder="placeholder" :disabled="disabled" @input="$emit(\'update:modelValue\', $event.target.value); $emit(\'input\', $event.target.value)" />',
        },
        CompatSelect: CompatSelectStub,
        CompatOption: { props: ['value', 'label'], template: '<span />' },
        CompatTable: { template: '<table><slot /></table>' },
        CompatTableColumn: true,
        CompatTag: { template: '<span><slot /></span>' },
        CompatPagination: true,
        CompatAlert: { props: ['title'], template: '<div role="alert">{{ title }}</div>' },
        CompatSwitch: true,
        CompatForm: {
          template: '<form><slot /></form>',
          methods: { validate: async () => true, clearValidate() {} },
        },
        CompatFormItem: {
          props: ['label', 'error'],
          template: '<div><label>{{ label }}</label><slot /><span v-if="error">{{ error }}</span></div>',
        },
        CompatDialog: defineComponent({
          props: { modelValue: Boolean },
          setup: (props, { slots }) => () =>
            props.modelValue ? [...(slots.default?.() ?? []), ...(slots.footer?.() ?? [])] : null,
        }),
      },
    },
  });
  try {
    const button = (label: string) => {
      const match = wrapper.findAll('button').find(element => element.text() === label);
      if (!match) throw new Error(`Missing button: ${label}`);
      return match;
    };
    await button('添加员工').trigger('click');
    await flushPromises();
    await wrapper.get('input[placeholder="请输入姓名"]').setValue('QA Employee');
    await wrapper.get('input[placeholder="请输入用户名"]').setValue('qa_employee');
    const role = wrapper.findAllComponents({ name: 'CompatSelect' })
      .find(select => select.props('placeholder') === '请选择角色');
    if (!role) throw new Error('Missing role select');
    role.vm.$emit('update:modelValue', 'operator');
    await flushPromises();

    const input = wrapper.get('input[type="password"]');
    expect((input.element as HTMLInputElement).value).toBe('123456');
    await input.setValue('');
    await button('确定').trigger('click');
    await flushPromises();
    expect(post).not.toHaveBeenCalled();
    await vi.waitFor(() => expect(wrapper.text()).toContain(i18n.global.t('validation.initialPassword.required')));

    await wrapper.get('input[type="password"]').setValue(` ${password}`);
    await button('确定').trigger('click');
    await flushPromises();
    expect(post).not.toHaveBeenCalled();
    await vi.waitFor(() => expect(wrapper.text()).toContain(i18n.global.t('validation.initialPassword.outerWhitespace')));

    await wrapper.get('input[type="password"]').setValue(password);
    await button('确定').trigger('click');
    await flushPromises();
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith('/F006/users', expect.objectContaining({
      username: 'qa_employee',
      password,
    }));
  } finally {
    wrapper.unmount();
  }
});
