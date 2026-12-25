import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { reactive } from 'vue';
import { i18n, loadLocaleModule } from '@/i18n';
import { nuxtPilotStubs } from '@/components/compat/testStubs';
import RecallPage from '../index.vue';
import {
  listFactoryRecalls,
  previewFactoryRecallByMaterial,
  type MaterialBatchRecallPreview,
} from '@/api/factoryRecall';

const routeState = reactive<{ query: Record<string, string> }>({ query: {} });
const router = { push: vi.fn(), replace: vi.fn() };
const apiGet = vi.fn();

vi.mock('@/views/quality/qualityFeedback', () => ({
  useQualityFeedback: () => ({
    notify: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
    confirmBox: vi.fn(),
    alertBox: vi.fn(),
    promptBox: vi.fn(),
  }),
}));
vi.mock('@/api/request', () => ({ get: (...args: unknown[]) => apiGet(...args), post: vi.fn() }));
vi.mock('@/api/factoryRecall', () => ({
  acknowledgeFactoryRecallShipment: vi.fn(),
  closeFactoryRecall: vi.fn(),
  createFactoryRecall: vi.fn(),
  createFactoryRecallReturn: vi.fn(),
  getFactoryRecall: vi.fn(),
  getFactoryRecallFollowUp: vi.fn(),
  listFactoryRecalls: vi.fn(),
  previewFactoryRecall: vi.fn(),
  previewFactoryRecallByMaterial: vi.fn(),
}));
vi.mock('@/store/modules/auth', () => ({ useAuthStore: () => ({ factoryId: 'F006', currentRole: 'quality_manager' }) }));
vi.mock('@/store/modules/permission', () => ({ usePermissionStore: () => ({ canWrite: () => true }) }));
vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => router,
}));

const samplePreview: MaterialBatchRecallPreview = {
  materialBatch: {
    id: 'MB-1',
    batchNumber: 'RM-2026-001',
    materialName: 'Fresh Beef',
    ownership: 'CUSTOMER_OWNED',
    status: 'AVAILABLE',
    remainingQuantity: 25,
    unit: 'kg',
  },
  productionBatches: [
    { id: '101', batchNumber: 'PB-101', productName: 'Beef Slice', resolved: true },
  ],
  finishedBatches: [
    { id: 'FG-1', batchNumber: 'FG-001', productName: 'Beef Slice', basis: 'SHARED_LINEAGE', reason: 'Multiple producers', quantity: 10, unit: 'kg', resolved: true },
    { id: 'FG-2', batchNumber: 'FG-002', productName: 'Beef Slice', basis: 'CANDIDATE', reason: 'Pending proof', quantity: null, unit: 'kg', resolved: true },
  ],
  shipments: [
    { id: 'SH-1', shipmentNumber: 'DLV-900', customerName: 'Customer A', quantity: 5, unit: 'kg', resolved: true },
  ],
  completeness: {
    status: 'INCOMPLETE',
    summary: '1 downstream gap',
    gaps: [{ kind: 'MISSING_UPSTREAM', nodeType: 'PRODUCTION_BATCH', nodeId: '101', batchNumber: 'PB-101', depth: 1, direction: 'DOWNSTREAM', reason: 'Unresolved edge' }],
  },
  boxExposure: null,
};

function mountPage() {
  return mount(RecallPage, {
    global: {
      plugins: [i18n],
      stubs: {
        ...nuxtPilotStubs,
        ListEmptyExplain: true,
        PrivateFilePreview: true,
        USelectMenu: {
          props: ['items'],
          template: `<div data-testid="u-select-stub"><slot name="empty" /></div>`,
        },
        CompatInput: {
          props: ['modelValue', 'placeholder'],
          emits: ['update:modelValue', 'keyup'],
          template: `<input :value="modelValue" :placeholder="placeholder" @input="$emit('update:modelValue', $event.target.value)" />`,
        },
        CompatButton: {
          props: ['disabled', 'loading'],
          emits: ['click'],
          template: `<button :disabled="disabled" @click="$emit('click')"><slot /></button>`,
        },
        CompatAlert: {
          props: ['title'],
          template: `<div role="alert">{{ title }}<slot /></div>`,
        },
        CompatTag: { template: `<span class="tag"><slot /></span>` },
        UCard: { template: `<section><slot name="header" /><slot /></section>` },
      },
    },
  });
}

describe('quality recalls raw-material preview (B303 & B042 empty slot)', () => {
  beforeEach(async () => {
    await loadLocaleModule('quality');
    routeState.query = {};
    vi.clearAllMocks();
    vi.mocked(listFactoryRecalls).mockResolvedValue([]);
    apiGet.mockResolvedValue({ success: true, data: { content: [], totalPages: 1 } });
    vi.mocked(previewFactoryRecallByMaterial).mockResolvedValue(samplePreview);
  });

  it('passes empty slot into ProductionBatchPicker when no production batches exist', async () => {
    const wrapper = mountPage();
    await flushPromises();
    expect(wrapper.find('[data-testid="recall-batch-picker-empty"]').exists()).toBe(true);
    wrapper.unmount();
  });

  it('switches to raw-material mode, displays read-only impact with basis badges, gaps, null boxExposure as —, and opens PB recall', async () => {
    const wrapper = mountPage();
    await flushPromises();

    await wrapper.get('[data-testid="recall-mode-material"]').trigger('click');
    await wrapper.get('[data-testid="recall-material-input"]').setValue('RM-2026-001');
    await wrapper.get('[data-testid="recall-material-submit"]').trigger('click');
    await flushPromises();

    expect(previewFactoryRecallByMaterial).toHaveBeenCalledWith('F006', 'RM-2026-001');
    expect(wrapper.text()).toContain('RM-2026-001');
    expect(wrapper.text()).toContain('PB-101');
    expect(wrapper.text()).toContain('FG-001');
    expect(wrapper.text()).toContain('FG-002');
    expect(wrapper.text()).toContain('DLV-900');
    expect(wrapper.get('[data-testid="recall-material-gaps"]').text()).toContain('Unresolved edge');
    // Null boxExposure renders as em-dash, never 0
    expect(wrapper.get('[data-testid="recall-material-box-exposure"]').text()).toContain('—');
    expect(wrapper.get('[data-testid="recall-material-box-exposure"]').text()).not.toContain('0');

    await wrapper.get('[data-testid="recall-material-open-pb"]').trigger('click');
    expect(router.replace).toHaveBeenCalledWith({ query: { batchId: '101' } });
    wrapper.unmount();
  });
});
