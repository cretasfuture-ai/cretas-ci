import { afterEach, describe, expect, it } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import DynamicEntityForm from '../DynamicEntityForm.vue';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import {
  customerFields, groupFields, productTypeFields, salesOrderFields, salesOrderItemFields,
} from '@/config/entityFieldConfigs';
import { setExplicitLocale, setLocaleContext } from '@/i18n/preferences';

afterEach(() => {
  localStorage.clear();
  setLocaleContext();
});

describe('dynamic entity form locale', () => {
  it.each([
    [productTypeFields, ['基本信息', '价格与商务', '库存与采购', '生产', '其他']],
    [customerFields, ['基本信息', '联系方式', '开票信息', '信用管理', '其他']],
    [salesOrderFields, ['基本信息', '金额信息', '物流', '财务状态', '关联', '其他']],
    [salesOrderItemFields, ['明细']],
  ] as const)('preserves each group identity and translates every heading in English and Italian %#', (fields, names) => {
    for (const locale of ['en-US', 'it-IT'] as const) {
      setExplicitLocale(locale);
      const groups = groupFields(fields);
      expect(groups.map(group => group.name)).toEqual(names);
      expect(groups.every(group => !/\p{Script=Han}/u.test(group.label))).toBe(true);
    }
  });

  it.each([
    ['Temperatura ambiente', '常温'],
    ['Refrigerato', '冷藏'],
    ['Congelato', '冷冻'],
  ])('emits the original temperature value for %s', async (label, value) => {
    const fields = productTypeFields.filter(field => field.key === 'temperatureZone');
    const wrapper = mount(DynamicEntityForm, {
      attachTo: document.body,
      props: { fields, modelValue: {} },
      global: {
        plugins: [ElementPlus],
        stubs: nuxtPilotStubs,
      },
    });
    try {
      expect(wrapper.text()).toContain('库存与采购');
      setExplicitLocale('it-IT');
      await flushPromises();
      expect(wrapper.text()).toContain('Scorte e acquisti');
      expect(groupFields(fields)[0].name).toBe('库存与采购');
      const select = wrapper.get('select');
      const option = select.findAll('option').find(item => item.text() === label);
      expect(option).toBeDefined();
      await select.setValue(option!.attributes('value')!);
      await flushPromises();
      expect(wrapper.emitted('update:modelValue')).toEqual([[{ temperatureZone: value }]]);
    } finally {
      wrapper.unmount();
    }
  });
});
