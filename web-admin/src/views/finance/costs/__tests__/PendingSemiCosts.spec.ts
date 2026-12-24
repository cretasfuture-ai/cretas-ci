import { flushPromises, shallowMount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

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
        UButton: { props: ['disabled', 'loading'], template: '<button :disabled="disabled"><slot /></button>' },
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
});
