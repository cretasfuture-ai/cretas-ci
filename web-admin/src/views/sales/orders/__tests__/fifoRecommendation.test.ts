import { describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { get } from '@/api/request';
import { loadLocaleModule } from '@/i18n';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import SalesOrderDetail from '../detail.vue';
import { splitFifo } from '../fifoRecommendation';

vi.mock('@/views/sales/salesFeedback', () => ({
  useSalesFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn(),
    alertBox: vi.fn(),
    promptBox: vi.fn(),
  }),
}));
vi.mock('@/api/request', () => ({
  get: vi.fn(), post: vi.fn(), put: vi.fn(), default: { get: vi.fn(), post: vi.fn() },
}));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'TEST-A', user: { id: 1 } }) }));
vi.mock('@/store/modules/permission', () => ({
  usePermissionStore: () => ({ canWrite: () => true, canAccess: () => true }),
}));
vi.mock('@/composables/useBusinessMode', () => ({ useBusinessMode: () => ({ label: (key: string) => key }) }));
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'SO1' }, query: {}, path: '/sales/orders/SO1' }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

describe('FIFO allocation and hold notices', () => {
  const skippedHolds = [{ message: 'Batch A unknown.', hint: 'Check unit.' }];
  const batch = { batchId: 'B', recommendedQuantity: 2 };

  it('leaves the allocation table empty for diagnostics alone', () => {
    expect(splitFifo([{ skippedHolds }])).toEqual({ batches: [], notice: 'Batch A unknown. Check unit.' });
  });

  it('keeps a real batch carrying diagnostics and excludes missing IDs', () => {
    const mixed = { ...batch, skippedHolds };
    expect(splitFifo([mixed, { batchId: ' ' }, { batchId: null }])).toEqual({
      batches: [mixed], notice: 'Batch A unknown. Check unit.',
    });
  });

  it('preserves ordinary recommendations', () => {
    expect(splitFifo([batch])).toEqual({ batches: [batch], notice: '' });
  });

  const recommended = { ...batch, batchNumber: 'B1', availableQuantity: 2, unit: 'kg' };
  it.each([
    ...['Reserved X', 'Reserved Y', '   ', ' Batch A unknown. Check unit. '].map(actionHint => ({
      scenario: 'mixed ' + actionHint, rows: [[{ ...recommended, skippedHolds }]], prefilled: true, notice: true, actionHint,
    })),
    { scenario: 'ordinary with hint', rows: [[recommended]], prefilled: true, notice: false, actionHint: 'Reserved X' },
    { scenario: 'diagnostic with hint', rows: [[{ skippedHolds }]], prefilled: false, notice: true, actionHint: 'Reserved X' },
    { scenario: 'diagnostic only', rows: [[{ skippedHolds }]], prefilled: false, notice: true },
    { scenario: 'mixed', rows: [[{ ...recommended, skippedHolds }]], prefilled: true, notice: true },
    { scenario: 'ordinary', rows: [[recommended]], prefilled: true, notice: false },
    { scenario: 'out of stock', rows: [[]], prefilled: false, notice: false },
    { scenario: 'material only', rows: [[]], prefilled: false, notice: false },
    { scenario: 'second line available', rows: [[{ skippedHolds }], [recommended]], prefilled: true, notice: true },
    { scenario: 'saved only', rows: [[]], prefilled: false, notice: false },
    { scenario: 'saved plus diagnostics', rows: [[], [{ skippedHolds }]], prefilled: false, notice: true },
  ])('shows accurate FIFO guidance in the allocation dialog: $scenario', async (entry) => {
    const { scenario, rows, prefilled, notice } = entry;
    const actionHint = 'actionHint' in entry ? entry.actionHint : undefined;
    await loadLocaleModule('sales');
    const hasSaved = scenario.startsWith('saved');
    const requested: number[] = [];
    const items = rows.map((_, i) => ({
      id: 'I' + i, productTypeId: 'P' + i, productName: 'Sample', deliveredQuantity: 5, unit: 'kg',
    }));
    vi.mocked(get).mockImplementation(async (path: string) => {
      let data: unknown = [];
      if (path.endsWith('/sales/orders/SO1')) data = { id: 'SO1', status: 'APPROVED', items: [] };
      if (path.endsWith('/sales/deliveries/D1')) data = { items };
      const index = items.findIndex(item => path.includes('/' + item.id + '/batch-allocations/recommend-fifo?'));
      if (hasSaved && path.endsWith('/I0/batch-allocations')) {
        data = [{ finishedGoodsBatchId: 'S', batchNumber: 'S1', allocatedQty: 3, unit: 'kg', eligible: true }];
      }
      if (index >= 0) {
        requested.push(index);
        data = rows[index];
      }
      return { success: true, data, actionHint: index >= 0 ? actionHint : undefined };
    });
    const page = mount(SalesOrderDetail, {
      global: {
        plugins: [ElementPlus],
        stubs: {
          ...nuxtPilotStubs,
          RouterLink: true,
          DocumentTraceDrawer: true,
        },
      },
    });
    try {
      await flushPromises();
      const vm = page.vm as unknown as {
        materialIdSet: Set<string>;
        openBatchAllocDialog(id: string, number: string): Promise<void>;
      };
      if (scenario === 'material only') vm.materialIdSet.add('P0');
      await vm.openBatchAllocDialog('D1', 'SHIP-1');
      await flushPromises();
      const dialog = page.findAll('[role="dialog"]').find(node => node.text().includes('成品批次分配'));
      expect(dialog).toBeDefined();
      const text = dialog!.text();
      expect(dialog!.findAll('table')).toHaveLength(prefilled || hasSaved ? 1 : 0);
      if (hasSaved) {
        expect(requested).toEqual(notice ? [1] : []);
        expect(dialog!.get('table').text()).toContain('S1');
        expect(text).toMatch(/分配合计:\s*3kg/);
      }
      expect(text.includes('Batch A unknown. Check unit.')).toBe(notice);
      if (actionHint) {
        const hints = dialog!.findAll('.compat-alert-title').map(node => node.text());
        const expected = notice ? ['Batch A unknown. Check unit.'] : [];
        const normalizedHint = actionHint.trim();
        if (prefilled && normalizedHint && normalizedHint !== 'Batch A unknown. Check unit.') expected.push(normalizedHint);
        expect(hints.filter(title => !title.includes('预填推荐批次'))).toEqual(expected);
        if (!prefilled && normalizedHint && normalizedHint !== 'Batch A unknown. Check unit.') {
          expect(dialog!.text()).toContain(normalizedHint);
        }
        expect(page.findAllComponents({ name: 'HeldBatchLinks' }).map(link => link.props('rows'))).toEqual([[]]);
      }
      if (prefilled) {
        expect(dialog!.get('table').text()).toContain('B1');
        expect(text).toMatch(/分配合计:\s*2kg/);
      }
      if (scenario === 'diagnostic only') expect(text).toMatch(/分配合计:\s*0kg/);
      if (scenario === 'out of stock') expect(text).toContain('请先完成生产入库');
      if (scenario === 'material only') expect(text).toContain('物料无需分配批次');
      expect(text.includes('预填推荐批次')).toBe(prefilled);
      expect(text.includes('可手动调整分配数量')).toBe(prefilled);
    } finally {
      page.unmount();
    }
  });
});
