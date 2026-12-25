import { defineComponent, h } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { expect, it, vi } from 'vitest';
import { CompatSelect } from '@/components/compat';
import { get, post } from '@/api/request';
import UserList from './list.vue';

const toastAdd = vi.hoisted(() => vi.fn());

vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'F-TEST' }) }));
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => ({ canWrite: () => true }) }));
vi.mock('@/api/request', () => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock('@nuxt/ui/composables/useToast', () => ({ useToast: () => ({ add: toastAdd }) }));
vi.mock('@nuxt/ui/composables/useOverlay', () => ({
  useOverlay: () => ({ create: () => ({ open: vi.fn().mockResolvedValue({ action: 'cancel', value: '' }), close: vi.fn() }) }),
}));

const NuxtStubs = {
  UCard: { template: '<section><header><slot name="header" /></header><slot /></section>' },
  UForm: { template: '<form><slot /></form>' },
  UFormField: {
    props: ['label', 'error'],
    template: '<div><slot name="label">{{ label }}</slot><slot /><span v-if="error" role="alert">{{ error }}</span></div>',
  },
  UInput: defineComponent({
    inheritAttrs: false,
    props: { modelValue: [String, Number], type: String, size: String, maxlength: [String, Number], disabled: Boolean, readonly: Boolean },
    emits: ['update:modelValue', 'change'],
    setup(props, { emit, attrs }) {
      return () => h('input', {
        placeholder: attrs.placeholder,
        value: props.modelValue,
        type: props.type,
        disabled: props.disabled,
        readonly: props.readonly,
        onInput: (event: Event) => emit('update:modelValue', (event.target as HTMLInputElement).value),
        onChange: (event: Event) => emit('change', event),
      });
    },
  }),
  UTextarea: { template: '<textarea />' },
  USelectMenu: {
    props: ['modelValue', 'placeholder'],
    emits: ['update:modelValue'],
    template: '<div class="select-stub" :data-placeholder="placeholder" />',
  },
  USelect: { template: '<select />' },
  UButton: {
    props: ['disabled', 'type'],
    emits: ['click'],
    template: '<button :type="type || \'button\'" :disabled="disabled" @click="$emit(\'click\', $event)"><slot /></button>',
  },
  UModal: {
    props: ['open'],
    template: '<section v-if="open" role="dialog"><slot name="content" /></section>',
  },
  UTable: { template: '<table />' },
  UBadge: { template: '<span><slot /></span>' },
  USwitch: { template: '<input type="checkbox" />' },
  UPagination: { template: '<nav />' },
  UIcon: { template: '<i />' },
};

it('posts an enabled account when an administrator submits the create dialog', async () => {
  toastAdd.mockReset();
  vi.mocked(get).mockResolvedValue({ success: true, data: { content: [], totalElements: 0 }, message: '' });
  vi.mocked(post).mockResolvedValue({ success: true, data: {}, message: '' });

  const wrapper = mount(UserList, { global: { stubs: NuxtStubs } });
  const clickButton = async (label: string) => {
    const button = wrapper.findAll('button').find(candidate => candidate.text() === label);
    expect(button).toBeDefined();
    await button?.trigger('click');
  };

  await flushPromises();
  await clickButton('添加账号');
  await wrapper.get('input[placeholder="字母、数字、下划线，3-20位"]').setValue('test_operator');
  const passwordInput = wrapper.get('input[placeholder="6-20位密码"]');
  await passwordInput.setValue('      ');
  await wrapper.get('input[placeholder="请输入真实姓名"]').setValue('测试用户');
  const role = wrapper.findAllComponents(CompatSelect).find(select => select.props('placeholder') === '请选择角色');
  expect(role).toBeDefined();
  role?.vm.$emit('update:modelValue', 'operator');
  await flushPromises();
  await clickButton('确认创建');
  await flushPromises();
  expect(post).not.toHaveBeenCalled();
  expect(toastAdd).toHaveBeenCalledWith(expect.objectContaining({
    color: 'warning',
    description: '密码不能全为空白字符',
  }));

  await passwordInput.setValue('Example!Pass9');
  await clickButton('确认创建');
  await flushPromises();

  expect(post).toHaveBeenCalledExactlyOnceWith('/F-TEST/users', {
    username: 'test_operator',
    password: 'Example!Pass9',
    fullName: '测试用户',
    phone: undefined,
    roleCode: 'operator',
    isActive: true,
  });
});
