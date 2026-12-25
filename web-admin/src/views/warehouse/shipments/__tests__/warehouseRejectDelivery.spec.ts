import { describe, expect, it, vi, beforeEach } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { defineComponent, h } from 'vue';

const { apiGet, apiPost, elMessage } = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
  elMessage: {
    success: vi.fn(),
    warning: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  },
}));
vi.mock('@/api/request', () => ({
  get: (...args: unknown[]) => apiGet(...args),
  post: (...args: unknown[]) => apiPost(...args),
}));
vi.mock('../../warehouseFeedback', () => ({
  useWarehouseFeedback: () => ({
    notify: elMessage,
    confirmBox: vi.fn(),
    alertBox: vi.fn(),
    promptBox: vi.fn(),
  }),
}));

vi.mock('@/store/modules/auth', () => ({
  useAuthStore: () => ({ factoryId: 'F006', currentRole: 'warehouse_manager' }),
}));
vi.mock('@/store/modules/permission', () => ({
  usePermissionStore: () => ({ canWrite: () => true, canViewPrice: false }),
}));
vi.mock('@/demo/f006NativeBridge', () => ({ useNativeDemoAdapters: vi.fn() }));

import ShipmentsList from '../list.vue';

const UButtonStub = defineComponent({
  name: 'UButton',
  props: { loading: Boolean, disabled: Boolean },
  emits: ['click'],
  setup(props, { slots, emit, attrs }) {
    return () => h('button', {
      type: 'button',
      disabled: props.disabled,
      ...attrs,
      onClick: (e: Event) => emit('click', e),
    }, slots.default?.());
  },
});

const UTableStub = defineComponent({
  name: 'UTable',
  props: { data: { type: Array, default: () => [] }, columns: { type: Array, default: () => [] } },
  setup(props, { slots }) {
    return () => h('div', { class: 'u-table-stub' }, (props.data as Array<Record<string, unknown>>).map((row, idx) =>
      h('div', { key: idx, class: 'u-table-row' }, [
        slots['deliveryNumber-cell']?.({ row: { original: row } }),
        slots['actions-cell']?.({ row: { original: row } }),
      ]),
    ));
  },
});

const UModalStub = defineComponent({
  name: 'UModal',
  props: { open: Boolean, title: String },
  emits: ['update:open'],
  setup(props, { slots }) {
    return () => (props.open
      ? h('div', { class: 'u-modal-stub', 'data-title': props.title }, [
        slots.body?.(),
        slots.footer?.(),
      ])
      : null);
  },
});

const UTextareaStub = defineComponent({
  name: 'UTextarea',
  props: { modelValue: { type: String, default: '' } },
  emits: ['update:modelValue'],
  setup(props, { emit, attrs }) {
    return () => h('textarea', {
      ...attrs,
      value: props.modelValue,
      onInput: (e: Event) => emit('update:modelValue', (e.target as HTMLTextAreaElement).value),
    });
  },
});

describe('B866 仓库出货确认流: 拒绝发货单按钮与弹窗', () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.clearAllMocks();
    apiGet.mockImplementation((url: string) => {
      if (url.includes('/warehouse/deliveries/pending')) {
        return Promise.resolve({
          success: true,
          data: {
            content: [{
              id: 'DLV-1',
              deliveryNumber: 'DLV-20261124-6986',
              customerName: '测试客户',
              status: 'DRAFT',
            }],
            totalElements: 1,
          },
        });
      }
      return Promise.resolve({ success: true, data: { content: [], totalElements: 0 } });
    });
    apiPost.mockResolvedValue({ success: true, data: { id: 'DLV-1', status: 'RETURNED' } });
  });

  function mountView() {
    return mount(ShipmentsList, {
      global: {
        stubs: {
          ConceptDisambiguationAlert: true,
          HeldBatchLinks: true,
          ListEmptyExplain: true,
          FormalDeliveries: true,
          UTabs: true,
          UAlert: true,
          UBadge: true,
          UInput: true,
          USelectMenu: true,
          UPagination: true,
          USlideover: true,
          UButton: UButtonStub,
          UTable: UTableStub,
          UModal: UModalStub,
          UTextarea: UTextareaStub,
        },
      },
    });
  }

  it('待确认行渲染「拒绝」按钮，点开弹窗校验原因后调用 POST /warehouse/deliveries/{id}/reject', async () => {
    const wrapper = mountView();
    await flushPromises();

    const rejectBtn = wrapper.get('[data-testid="shipments-open-reject"]');
    expect(rejectBtn.text()).toContain('拒绝');

    await rejectBtn.trigger('click');
    await flushPromises();

    // 空原因点击确认应提示 warning 且不发请求
    await wrapper.get('[data-testid="warehouse-reject-delivery"]').trigger('click');
    expect(elMessage.warning).toHaveBeenCalledTimes(1);
    expect(apiPost).not.toHaveBeenCalled();

    // 填写拒绝原因后提交
    await wrapper.get('[data-testid="warehouse-reject-reason"]').setValue('库存不足，需重新备货');
    await wrapper.get('[data-testid="warehouse-reject-delivery"]').trigger('click');
    await flushPromises();

    expect(apiPost).toHaveBeenCalledWith(
      '/F006/warehouse/deliveries/DLV-1/reject',
      { reason: '库存不足，需重新备货' },
    );
    expect(elMessage.success).toHaveBeenCalledTimes(1);
    // 成功后刷新待确认列表（初始 1 次 + 成功后 1 次）
    const pendingCalls = apiGet.mock.calls.filter(([url]) => String(url).includes('/warehouse/deliveries/pending'));
    expect(pendingCalls.length).toBe(2);
  });
});
