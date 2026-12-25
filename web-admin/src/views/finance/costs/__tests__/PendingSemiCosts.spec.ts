import { flushPromises, shallowMount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import { nuxtPilotStubs } from '@/components/compat/testStubs';

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('@/api/request', () => api);
vi.mock('@/store/modules/auth', () => ({
  useAuthStore: () => ({ currentRole: 'finance_manager' }),
}));
vi.mock('@/i18n-pilot/useT', () => ({
  useT: () => ({ t: (key: string) => key }),
}));

import PendingSemiCosts from '../PendingSemiCosts.vue';

describe('PendingSemiCosts ambiguous plan visibility', () => {
  it('shows a multi-plan pool but keeps direct cost entry disabled', async () => {
    api.get.mockResolvedValue({ success: true, data: [{
      stockId: 41, planId: null, ambiguous: true,
      plans: [{ planId: 'PLAN-A', period: '2026-11' }, { planId: 'PLAN-B', period: '2026-12' }],
      batch: 'SFI-41', product: 'SFI', unit: 'kg', quantity: 10, version: 2, outputs: 2, shipments: 1,
    }] });

    const wrapper = shallowMount(PendingSemiCosts, {
      props: { factoryId: 'F006' },
      global: { stubs: {
        UTable: nuxtPilotStubs.UTable,
        UButton: { props: ['disabled', 'loading'], template: '<button :disabled="disabled"><slot /></button>' },
        UInput: { props: ['modelValue', 'placeholder'], template: '<input :value="modelValue" :placeholder="placeholder" />' },
        UPagination: { props: ['page', 'total'], template: '<div data-testid="pager">{{ page }}/{{ total }}</div>' },
      } },
    });
    await flushPromises();

    expect(wrapper.text()).toContain('common.semiCost.ambiguous');
    expect(wrapper.text()).toContain('PLAN-A');
    expect(wrapper.text()).toContain('2026-12');
    expect(wrapper.text()).toContain('common.semiCost.ambiguousHint');
    const action = wrapper.findAll('button').find(button => button.text().includes('common.semiCost.reviewOnly'));
    expect(action?.attributes('disabled')).toBeDefined();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('resolves raw UUID product ids from the factory catalog and paginates beyond 10 rows', async () => {
    const uuid = 'f66143db-90b2-4460-8b5b-9ce1b1340e19';
    const unresolved = '466cebe0-d98e-42b7-a012-e0259b42c2cd';
    const rows = Array.from({ length: 12 }, (_, idx) => ({
      stockId: idx + 1, batch: `QA-BATCH-${idx + 1}`,
      product: idx === 0 ? uuid : unresolved,
      unit: 'kg', quantity: 5, version: 1, shipments: 1,
    }));
    api.get.mockImplementation(async (url: string) => {
      if (url.endsWith('/product-types')) {
        return { success: true, data: { content: [{ id: uuid, name: '酱牛肉' }] } };
      }
      if (url.endsWith('/policy')) return { success: true, data: { mode: 'A', freezePending: false } };
      if (url.endsWith('/waiting-on-source')) return { success: true, data: [] };
      return { success: true, data: rows };
    });

    const wrapper = shallowMount(PendingSemiCosts, {
      props: { factoryId: 'F006', finished: true },
      global: { stubs: {
        UTable: nuxtPilotStubs.UTable,
        UButton: { props: ['disabled', 'loading'], template: '<button :disabled="disabled"><slot /></button>' },
        UInput: { props: ['modelValue', 'placeholder'], template: '<input :value="modelValue" :placeholder="placeholder" />' },
        UPagination: { props: ['page', 'total'], template: '<div data-testid="pager">{{ page }}/{{ total }}</div>' },
      } },
    });
    await flushPromises();

    expect(wrapper.text()).toContain('酱牛肉');
    expect(wrapper.text()).toContain('466cebe0…');
    expect(wrapper.findAll('tbody tr')).toHaveLength(10);
    expect(wrapper.get('[data-testid="pager"]').text()).toBe('1/12');
  });
});
