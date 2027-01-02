import { expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import ElementPlus from 'element-plus';
import type { ComputedRef } from 'vue';
import M67 from '../M67CostSummary.vue';
import ByProduct from '../ProductCostByProduct.vue';
import { get } from '@/api/request';

const permission = vi.hoisted(() => ({ canViewPrice: true }));
let contexts: ComputedRef<{ dataSummary: string }[]>;
vi.mock('@/utils/echarts', () => ({ default: { init: vi.fn() } }));
vi.mock('@/api/request', () => ({ get: vi.fn() }));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'TEST' }) }));
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => permission }));
vi.mock('@/views/smart-bi/components/analysis/pageAiChat', async importOriginal => ({
  ...await importOriginal<object>(),
  usePageAiContexts: (_: unknown, value: typeof contexts) => { contexts = value; },
}));
const global = { plugins: [ElementPlus], stubs: { ...nuxtPilotStubs, CompatDatePicker: true } };

it.each(['mixed', 'complete', 'masked'])('M67 footer and AI: %s', async mode => {
  permission.canViewPrice = mode !== 'masked';
  const second = mode === 'complete' ? { totalCost: 5, costComplete: true }
    : { totalCost: null, knownCostSubtotal: null, costComplete: false, missingCostItems: ['LABOR_COST_UNKNOWN'], costNote: 'Batch B2' };
  vi.mocked(get).mockResolvedValue({ success: true, data: [{ totalCost: 20, costComplete: true }, second] });
  const w = mount(M67, { global });
  await flushPromises();
  const footer = w.get('.cost-summary-footer').text();
  const ai = contexts.value[0]!.dataSummary;
  if (mode === 'mixed') {
    expect(footer).toContain('¥20.00（含 1 单待补成本，人工成本未知，Batch B2）');
    expect(w.find('.cost-partial-tag').exists()).toBe(true);
    expect(ai).toContain('costComplete=false');
    expect(ai).toContain('人工成本未知');
    expect(ai).toContain('Batch B2');
    expect(ai).not.toContain('合计总成本');
  } else {
    expect(footer).toBe(mode === 'complete' ? '合计¥25.00' : '合计—');
    expect(ai).not.toMatch(/costComplete=false|Batch B2/);
    if (mode === 'masked') expect(w.text() + ai).not.toMatch(/¥|待补/);
    else expect(ai).toContain('合计总成本 ¥25.00');
  }
  w.unmount();
});

it.each(['mixed', 'complete', 'masked', 'page-only'])('product group, page and AI: %s', async mode => {
  permission.canViewPrice = true;
  const group = { productName: 'A', weightedUnitCost: 20, orders: [{}], costComplete: true };
  const second = { ...group, productName: 'B', weightedUnitCost: 5, costComplete: mode !== 'mixed',
    orders: mode === 'mixed' ? [{}, { ineligibleReason: 'MATERIAL_PRICE_MISSING' }] : [{}] };
  vi.mocked(get).mockResolvedValue({ success: true, data: { groups: [group, second], priceMasked: mode === 'masked',
    costComplete: mode === 'complete', costNote: mode === 'page-only' ? 'Batch P1' : null } });
  const w = mount(ByProduct, { global });
  await flushPromises();
  const ai = contexts.value[0]!.dataSummary;
  if (mode === 'mixed') {
    expect(w.get('.alert').text()).toContain('成本不完整 · 缺少原料价格');
    expect(w.get('.cost-warning').text()).toContain('缺少原料价格');
    expect(ai).toContain('B: ¥5.00 · costComplete=false · 成本不完整 · 缺少原料价格');
    expect(ai.startsWith('costComplete=false')).toBe(true);
  } else if (mode === 'page-only') {
    expect(w.get('.alert').text()).toContain('Batch P1');
    expect(ai).toContain('costComplete=false · 成本不完整 · Batch P1');
  } else {
    expect(w.text() + ai).not.toMatch(/成本不完整|costComplete=false/);
    if (mode === 'masked') expect(w.text() + ai).not.toContain('¥');
    else {
      expect(w.text()).toContain('¥20.00');
      expect(ai).toBe('A: ¥20.00; B: ¥5.00');
    }
  }
  w.unmount();
});

it.each([true, false])('M67 scopes the chart, footer and AI to visible orders (permission %s)', async allowed => {
  permission.canViewPrice = allowed;
  const costs = { rawMaterialCost: 10, laborCost: 2, packagingCost: 3, seasoningCost: 1, totalCost: 16 };
  vi.mocked(get).mockResolvedValue({ success: true, data: [
    { ...costs, productName: 'Alpha' }, { ...costs, productName: 'Beta' },
    { ...costs, productName: 'Secret', processSecret: { hiddenFields: ['totalCost'] } },
  ] });
  const w = mount(M67, { global: { ...global, stubs: { ...global.stubs, ProductCostStack: true } } });
  await flushPromises();
  const bars = () => w.findComponent({ name: 'ProductCostStack' });
  if (allowed) expect(bars().props('bars')).toHaveLength(2);
  else expect(bars().exists()).toBe(false);
  w.getComponent({ name: 'CompatSelect' }).vm.$emit('update:modelValue', 'Beta');
  await flushPromises();
  expect(contexts.value[0].dataSummary).not.toMatch(/Secret|Alpha/);
  if (allowed) {
    expect(bars().props('bars')).toMatchObject([{ label: 'Beta', values: [10, 2, 1, 3] }]);
    expect(w.get('.cost-summary-footer').text()).toContain('¥16');
  } else expect(w.text() + contexts.value[0].dataSummary).not.toContain('¥');
  w.unmount();
});

it.each([true, false])('group chart and detail honor price permission and secret masks (%s)', async allowed => {
  permission.canViewPrice = allowed;
  const costs = { sumMaterialCost: 10, sumLaborCost: 3, weightedUnitCost: 13, orders: [], signals: [] };
  vi.mocked(get).mockResolvedValue({ success: true, data: { groups: [
    { ...costs, productName: 'Alpha', productTypeId: 'a' },
    { ...costs, productName: 'Beta', productTypeId: 'b', secretMasked: true, weightedUnitCost: 999 },
  ] } });
  const w = mount(ByProduct, { global: { ...global, stubs: { ...global.stubs, ProductCostStack: true } } });
  await flushPromises();
  const bars = () => w.findComponent({ name: 'ProductCostStack' });
  if (allowed) expect(bars().props('bars')).toMatchObject([{ label: 'Alpha', values: [10, 3] }]);
  else expect(w.text() + contexts.value[0].dataSummary).not.toContain('¥');
  w.getComponent({ name: 'CompatSelect' }).vm.$emit('update:modelValue', 'b');
  await flushPromises();
  expect(bars().exists()).toBe(false);
  expect(contexts.value[0].dataSummary).toContain('Beta');
  expect(w.get('tbody').text() + contexts.value[0].dataSummary).not.toMatch(/Alpha|999/);
  expect(w.getComponent({ name: 'CompatSelect' }).text()).toContain('Alpha');
  w.unmount();
});
