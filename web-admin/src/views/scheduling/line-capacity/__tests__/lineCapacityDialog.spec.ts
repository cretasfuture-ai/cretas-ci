/**
 * 产线产能页回归网 (2026-11-13 验收发现两个问题):
 * 1. 「本厂单位」提示直接露出英文配置 key (production.capacity.package_unit_mode)。取值 FACTORY_UNIT 是用户要填的值, 保留; key 不许露。
 * 2. 「设定产能」弹窗里的下拉点一下就关, 选不了。
 * 使用真实 CompatRadioGroup/CompatRadioButton 与 CompatForm/CompatFormItem 验证交互行为。
 */
import { defineComponent, h, type PropType } from 'vue';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import type { TableColumn, TableRow } from '@nuxt/ui/components/Table.vue';
import { CompatRadioButton, CompatRadioGroup } from '@/components/compat';
import { nuxtUiStubs } from '@/__tests__/helpers/nuxtUiStubs';

const harness = vi.hoisted(() => ({ get: vi.fn(), list: vi.fn(), save: vi.fn() }));
const feedback = vi.hoisted(() => ({
  notify: { success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() },
  confirmBox: vi.fn(),
  alertBox: vi.fn(),
  promptBox: vi.fn(),
}));

vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'F006' }) }));
vi.mock('@/store/modules/permission', () => ({
  usePermissionStore: () => ({ canWrite: () => true }),
}));
vi.mock('@/api/request', () => ({ get: harness.get }));
vi.mock('../../schedulingFeedback', () => ({ useSchedulingFeedback: () => feedback }));
vi.mock('@/api/scheduling', () => ({
  getProductionLines: vi.fn().mockResolvedValue({
    success: true,
    data: [{ id: 'L1', name: 'QA-卤制一线' }, { id: 'L2', name: 'QA-卤制二线' }],
  }),
  createProductionLine: vi.fn(),
  getLineCapacityConfigs: harness.list.mockResolvedValue({ success: true, data: [] }),
  setLineCapacity: harness.save,
  deleteLineCapacity: vi.fn(),
  getProductEquipmentRequirements: vi.fn().mockResolvedValue({ success: true, data: [] }),
  setProductEquipment: vi.fn(),
}));

import LineCapacity from '../index.vue';

const tableStub = defineComponent({
  props: {
    data: { type: Array as PropType<Record<string, unknown>[]>, default: () => [] },
    columns: { type: Array as PropType<TableColumn<Record<string, unknown>>[]>, default: () => [] },
    getRowId: Function as PropType<(row: Record<string, unknown>, index: number) => string>,
  },
  setup(props) {
    return () => h('table', [
      h('thead', [h('tr', props.columns.map(col => h('th', typeof col.header === 'function' ? col.header({} as never) : String(col.header ?? ''))))]),
      h('tbody', props.data.map((item, index) => h('tr', props.columns.map(col => {
        const row = { original: item, index, id: props.getRowId?.(item, index) ?? String(index) } as TableRow<Record<string, unknown>>;
        const value = 'accessorFn' in col && typeof col.accessorFn === 'function' ? col.accessorFn(item, index) : undefined;
        return h('td', typeof col.cell === 'function' ? [col.cell({ row, getValue: () => value } as never)] : String(value ?? ''));
      })))),
    ]);
  },
});
const cardStub = { template: '<section><slot name="header" /><slot /></section>' };
const dialogStub = {
  props: ['modelValue', 'title'],
  template: '<section v-if="modelValue" role="dialog" class="compat-dialog" :aria-label="title"><h2 class="compat-dialog-title">{{ title }}</h2><slot /><slot name="footer" /></section>',
};
const formItemStub = {
  props: ['label', 'error'],
  template: '<div class="compat-form-item"><label>{{ label }}</label><slot /><span v-if="error" class="compat-form-item-error">{{ error }}</span></div>',
};
const selectStub = {
  name: 'CompatSelect',
  props: ['modelValue'],
  emits: ['update:modelValue', 'change'],
  template: '<div class="compat-select" @click.stop><slot /></div>',
};
const optionStub = {
  props: ['label', 'value'],
  template: '<div class="compat-option" :data-value="value">{{ label }}</div>',
};

async function mountPage() {
  harness.get.mockImplementation((url: string) =>
    Promise.resolve({
      success: true,
      data: url.includes('equipment') ? { content: [] } : [{ id: 'P1', name: 'QA-猪蹄' }],
    }));
  const wrapper = mount(LineCapacity, {
    attachTo: document.body,
    global: {
      stubs: {
        ...nuxtUiStubs,
        UTable: tableStub,
        UCard: cardStub,
        CompatDialog: dialogStub,
        CompatForm: { template: '<form><slot /></form>' },
        CompatFormItem: formItemStub,
        CompatSelect: selectStub,
        CompatOption: optionStub,
        CompatDatePicker: {
          name: 'CompatDatePicker',
          props: ['modelValue', 'valueFormat', 'disabledDate', 'type', 'placeholder'],
          emits: ['update:modelValue'],
          template: '<input class="compat-date-picker" :value="modelValue ?? \'\'" />',
        },
        CompatRadioGroup,
        CompatRadioButton,
      },
    },
  });
  await flushPromises();
  return wrapper;
}

async function openDialog(wrapper: ReturnType<typeof mount>) {
  const btn = wrapper.findAll('button').find(b => b.text().includes('设定产能'))!;
  await btn.trigger('click');
  await flushPromises();
}

const dialogVisible = () => !!document.querySelector('[role="dialog"][aria-label^="设定产能"]');

describe('产线产能 — 设定产能弹窗', () => {
  beforeEach(() => { document.body.innerHTML = ''; });

  it('shows both versions and sends a scheduled local time only when selected', async () => {
    const row = { id: 1, productionLineId: 'L1', productTypeId: 'P1', capacityUnit: 'KG',
      capacityPerHour: 80, source: 'FACTORY_CONFIG', effectiveFrom: '2026-01-01T10:00:00', upcoming: false };
    harness.list.mockResolvedValueOnce({ success: true, data: [row,
      { ...row, id: 2, effectiveFrom: '2030-04-02T08:15:00', upcoming: true, capacityPerHour: 30 }] });
    harness.save.mockResolvedValue({ success: true });
    const wrapper = await mountPage();
    expect(wrapper.text()).toContain('当前生效');
    expect(wrapper.text()).toContain('待生效');
    expect(wrapper.text()).toContain('2030-04-02 08:15:00');
    await wrapper.findAll('button').find(b => b.text() === '修改')!.trigger('click');
    await flushPromises();
    const picker = wrapper.findComponent({ name: 'CompatDatePicker' });
    expect(picker.props('valueFormat')).toBe('YYYY-MM-DDTHH:mm:ss');
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const disabled = picker.props('disabledDate')!;
    expect(disabled(new Date(today.getTime() - 1))).toBe(true);
    expect(disabled(today)).toBe(false);
    const saveButton = Array.from(document.querySelectorAll<HTMLButtonElement>('.compat-dialog button'))
      .find(b => b.textContent?.trim() === '保存')!;
    picker.vm.$emit('update:modelValue', today.toLocaleDateString('sv-SE') + 'T00:00:00');
    await flushPromises();
    expect(saveButton.disabled).toBe(true);
    await vi.waitFor(() => expect(document.querySelector('.compat-form-item-error')?.textContent).toContain('请选择未来时间'));
    picker.vm.$emit('update:modelValue', null);
    await flushPromises();
    expect(saveButton.disabled).toBe(false);
    picker.vm.$emit('update:modelValue', '2031-01-02T08:15:00');
    await flushPromises();
    saveButton.click();
    await flushPromises();
    expect(harness.save).toHaveBeenCalledWith('F006', expect.objectContaining({
      productionLineId: 'L1', productTypeId: 'P1', effectiveFrom: '2031-01-02T08:15:00',
    }));
    await openDialog(wrapper);
    expect(wrapper.findComponent({ name: 'CompatDatePicker' }).props('modelValue')).toBeNull();
    wrapper.unmount();
  });

  it('选「本厂单位」后的提示是中文, 不露出英文配置 key', async () => {
    const wrapper = await mountPage();
    await openDialog(wrapper);
    await flushPromises();
    const radios = Array.from(document.querySelectorAll('[role="radiogroup"] label')) as HTMLElement[];
    await radios.find(r => r.textContent?.includes('本厂单位'))!.querySelector('input')!.click();
    await flushPromises();
    const hint = document.querySelector('.unit-hint')?.textContent ?? '';
    expect(hint).not.toMatch(/package_unit_mode|production\.capacity/);
    expect(hint).toContain('业务阈值');
    wrapper.unmount();
  });

  it('在弹窗里点开下拉并选中一项: 弹窗不关, 值写进去了', async () => {
    const wrapper = await mountPage();
    await openDialog(wrapper);
    await flushPromises();
    expect(dialogVisible()).toBe(true);

    const dialogWrapper = wrapper.get('[aria-label^="设定产能"]');
    const lineSelect = dialogWrapper.findAllComponents({ name: 'CompatSelect' })[0];
    lineSelect.vm.$emit('update:modelValue', 'L2');
    await flushPromises();
    expect(dialogVisible()).toBe(true);
    expect(document.querySelector('.compat-dialog-title')?.textContent).toContain('QA-卤制二线');
    wrapper.unmount();
  });
});
