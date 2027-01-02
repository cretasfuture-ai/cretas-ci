import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeAll, expect, it, vi } from 'vitest';
import { loadLocaleModule } from '@/i18n';
import { setExplicitLocale } from '@/i18n/preferences';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import PendingTransferConfirmWidget from '../PendingTransferConfirmWidget.vue';

const get = vi.fn();
vi.mock('@/api/request', () => ({ get: (path: string) => get(path) }));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'F006', hasRole: () => true }) }));
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }));

beforeAll(() => loadLocaleModule('warehouse'));
afterEach(() => setExplicitLocale());

it.each([
  ['zh-CN', '待确认入库的调拨单', '去确认入库', '未指定仓库 → 未知仓库(12345678)', '加载待确认调拨失败'],
  ['en-US', 'Transfers awaiting receipt confirmation', 'Confirm receipt', 'No warehouse specified → Unknown warehouse (12345678)', 'Failed to load transfers awaiting confirmation'],
  ['it-IT', 'Trasferimenti in attesa di conferma di ricezione', 'Conferma arrivo', 'Magazzino non specificato → Magazzino sconosciuto (12345678)', 'Impossibile caricare i trasferimenti in attesa di conferma'],
])('renders the transfer and refresh error in %s', async (locale, title, confirm, route, error) => {
  setExplicitLocale(locale);
  get.mockResolvedValueOnce({ success: true, data: [{
    id: '1', transferNumber: 'TR-1', status: 'APPROVED', sourceFactoryId: 'F006', targetFactoryId: 'F006',
    sourceWarehouseId: null, targetWarehouseId: '123456789',
  }] }).mockResolvedValueOnce({ success: true, data: [] }).mockResolvedValueOnce({ success: false });
  const wrapper = mount(PendingTransferConfirmWidget, {
    global: {
      plugins: [ElementPlus],
      stubs: {
        ...nuxtPilotStubs,
        UChip: { template: '<span class="compat-badge"><slot /></span>' },
      },
    },
  });
  await flushPromises();

  expect(wrapper.get('.title').text()).toContain(title);
  expect(wrapper.get('[role="alert"]').text()).toContain(confirm);
  expect(wrapper.get('tbody').text()).toContain(route);
  expect(wrapper.get('tbody button').text()).toBe(confirm);
  await wrapper.get('.widget-header button').trigger('click');
  await flushPromises();
  expect(wrapper.text()).toContain(error);
  expect(wrapper.text()).not.toContain('warehouse.pendingTransfer.');
  if (locale !== 'zh-CN') expect(wrapper.text()).not.toMatch(/\p{Script=Han}/u);
});
