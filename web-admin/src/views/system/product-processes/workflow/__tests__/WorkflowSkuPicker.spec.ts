import { mount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import WorkflowSkuPicker from '../WorkflowSkuPicker.vue';

const SEMI_OPTIONS = [
  { id: 'SKU-PIG-SEMI', name: '五香去骨猪蹄半成品', unit: 'kg' },
  { id: 'SKU-CHICKEN-SEMI', name: '干式熟成鸡半成品', unit: 'kg' },
];
const FINISHED_OPTIONS = [
  { id: 'SKU-PIG-FIN', name: '五香去骨猪蹄 400g', unit: '盒' },
];

interface CascaderNode {
  value: string;
  label: string;
  name?: string;
  isCreate?: boolean;
  isSearch?: boolean;
  searchKind?: 'SEMI' | 'FINISHED';
  children?: CascaderNode[];
}

function mountPicker(modelValue = '') {
  return mount(WorkflowSkuPicker, {
    props: {
      modelValue,
      semiOptions: SEMI_OPTIONS,
      finishedOptions: FINISHED_OPTIONS,
      testId: 'sku-picker',
    },
    global: {
      stubs: {
        CompatInput: {
          name: 'CompatInput',
          props: ['modelValue', 'placeholder', 'clearable', 'size'],
          emits: ['update:modelValue'],
          template: '<input :value="modelValue" :placeholder="placeholder" @input="$emit(\'update:modelValue\', $event.target.value)" />',
        },
      },
    },
  });
}

describe('WorkflowSkuPicker (真·两级 cascader)', () => {
  it('一级只有「半成品/成品」，二级才是各自 SKU', async () => {
    const wrapper = mountPicker();
    await wrapper.get('[data-testid="sku-picker"]').trigger('click');
    const popper = wrapper.get('[data-testid="workflow-sku-picker-popper"]');
    expect(popper.findAll('[data-testid^="sku-branch-"]').map((b) => b.text().replace('›', '').trim()))
      .toEqual(['半成品', '成品']);
    expect(wrapper.find('[data-testid="sku-submenu-semi"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="sku-submenu-finished"]').exists()).toBe(false);

    const vm = wrapper.vm as unknown as { cascaderOptions: CascaderNode[] };
    expect(vm.cascaderOptions.map((o) => o.label)).toEqual(['半成品', '成品']);
    expect(vm.cascaderOptions[0].children?.map((c) => c.value)).toEqual([
      '__SEARCH_SEMI__', '__CREATE__', 'SKU-PIG-SEMI', 'SKU-CHICKEN-SEMI',
    ]);
    expect(vm.cascaderOptions[1].children?.map((c) => c.value)).toEqual(['__SEARCH_FINISHED__', 'SKU-PIG-FIN']);
  });

  it('搜索固定在二级首行，现场创建半成品紧随其后，成品分支不含创建入口', async () => {
    const wrapper = mountPicker();
    await wrapper.get('[data-testid="sku-picker"]').trigger('click');
    await wrapper.get('[data-testid="sku-branch-semi"]').trigger('click');
    const semiSubmenu = wrapper.get('[data-testid="sku-submenu-semi"]');
    expect(semiSubmenu.find('[data-testid="sku-search-semi"]').exists()).toBe(true);
    expect(semiSubmenu.find('[data-testid="sku-option-create"]').exists()).toBe(true);

    await wrapper.get('[data-testid="sku-branch-finished"]').trigger('click');
    const finSubmenu = wrapper.get('[data-testid="sku-submenu-finished"]');
    expect(finSubmenu.find('[data-testid="sku-search-finished"]').exists()).toBe(true);
    expect(finSubmenu.find('[data-testid="sku-option-create"]').exists()).toBe(false);
  });

  it('选中叶子后直接 emit 扁平 skuId 并收起下拉', async () => {
    const wrapper = mountPicker();
    await wrapper.get('[data-testid="sku-picker"]').trigger('click');
    await wrapper.get('[data-testid="sku-branch-semi"]').trigger('click');
    await wrapper.get('[data-testid="sku-option-SKU-PIG-SEMI"]').trigger('click');
    await wrapper.vm.$nextTick();

    expect(wrapper.emitted('change')).toEqual([['SKU-PIG-SEMI']]);
    expect(wrapper.find('[data-testid="workflow-sku-picker-popper"]').exists()).toBe(false);
  });

  it('keeps the dropdown inside the canvas, shields wheel events, and closes on Esc or outside click', async () => {
    const wrapper = mountPicker();
    const trigger = wrapper.get('[data-testid="sku-picker"]');
    expect(trigger.classes()).toContain('nodrag');
    expect(trigger.classes()).toContain('nowheel');
    expect(trigger.classes()).toContain('workflow-sku-picker');

    await trigger.trigger('click');
    const popper = wrapper.get('[data-testid="workflow-sku-picker-popper"]');
    expect(popper.classes()).toContain('nowheel');
    expect(wrapper.element.contains(popper.element)).toBe(true);

    const parentWheel = vi.fn();
    wrapper.element.addEventListener('wheel', parentWheel);
    await popper.trigger('wheel', { deltaY: 120 });
    expect(parentWheel).not.toHaveBeenCalled();

    await popper.trigger('keydown', { key: 'Escape' });
    expect(wrapper.find('[data-testid="workflow-sku-picker-popper"]').exists()).toBe(false);

    await trigger.trigger('click');
    document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
    await wrapper.vm.$nextTick();
    expect(wrapper.find('[data-testid="workflow-sku-picker-popper"]').exists()).toBe(false);
  });

  it('filters each submenu from its first-row search with pinyin initials or SKU code', async () => {
    const wrapper = mountPicker();
    await wrapper.get('[data-testid="sku-picker"]').trigger('click');
    await wrapper.get('[data-testid="sku-branch-semi"]').trigger('click');
    const searchInput = wrapper.get('[data-testid="sku-search-semi"]');

    await searchInput.setValue('gsscj');
    await wrapper.vm.$nextTick();
    expect(wrapper.find('[data-testid="sku-option-create"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="sku-option-SKU-CHICKEN-SEMI"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="sku-option-SKU-PIG-SEMI"]').exists()).toBe(false);

    const vm = wrapper.vm as unknown as {
      setSearchQuery: (kind: 'SEMI' | 'FINISHED', value: string) => void;
    };
    vm.setSearchQuery('SEMI', 'SKU-PIG');
    await wrapper.vm.$nextTick();
    expect(wrapper.find('[data-testid="sku-option-create"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="sku-option-SKU-PIG-SEMI"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="sku-option-SKU-CHICKEN-SEMI"]').exists()).toBe(false);
  });

  it('filterNode 支持拼音首字母/字面子串, 大小写不限; 创建入口搜索时始终保留', () => {
    const vm = mountPicker().vm as unknown as {
      filterNode: (node: { data?: CascaderNode; text?: string }, keyword: string) => boolean;
    };
    // zt = 猪蹄 拼音首字母
    expect(vm.filterNode({ data: { value: 'SKU-PIG-SEMI', label: '五香去骨猪蹄半成品', name: '五香去骨猪蹄半成品' } }, 'zt')).toBe(true);
    expect(vm.filterNode({ data: { value: 'SKU-CHICKEN-SEMI', label: '干式熟成鸡半成品', name: '干式熟成鸡半成品' } }, 'zt')).toBe(false);
    // 创建入口无论搜什么都保留 (不留死胡同)
    expect(vm.filterNode({ data: { value: '__CREATE__', label: '＋ 现场创建半成品 SKU', isCreate: true } }, 'xxxyyy')).toBe(true);
  });
});
