<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useT } from '@/i18n-pilot/useT';
import request from '@/api/request';
import { CompatAlert, CompatButton } from '@/components/compat';

type PreviewMode = 'external' | 'internal';

const props = withDefaults(defineProps<{
  open: boolean;
  factoryId: string;
  orderId: string;
  orderNumber?: string;
  canViewPrice?: boolean;
}>(), {
  orderNumber: '',
  canViewPrice: true,
});

const emit = defineEmits<{
  'update:open': [value: boolean];
}>();

const { t } = useT();

const mode = ref<PreviewMode>('external');
const loading = ref(false);
const errorMessage = ref('');
const previewBlobUrl = ref<string | null>(null);
const previewFrame = ref<HTMLIFrameElement | null>(null);
let requestSeq = 0;

const modalOpen = computed({
  get: () => props.open,
  set: (value: boolean) => emit('update:open', value),
});

const effectiveExternal = computed(() => !props.canViewPrice || mode.value === 'external');

function revokePreviewUrl() {
  if (previewBlobUrl.value) {
    URL.revokeObjectURL(previewBlobUrl.value);
    previewBlobUrl.value = null;
  }
}

async function loadPreview() {
  if (!props.open || !props.factoryId || !props.orderId) return;
  const currentSeq = ++requestSeq;
  loading.value = true;
  errorMessage.value = '';
  revokePreviewUrl();
  try {
    const response = await request.get(
      `/${props.factoryId}/purchase/orders/${props.orderId}/pdf`,
      {
        params: { external: effectiveExternal.value, inline: true },
        responseType: 'blob',
      },
    );
    if (currentSeq !== requestSeq || !props.open) return;
    const blob = new Blob([response.data], { type: 'application/pdf' });
    previewBlobUrl.value = URL.createObjectURL(blob);
  } catch {
    if (currentSeq !== requestSeq) return;
    errorMessage.value = t('procurement.printPreview.loadFailed');
  } finally {
    if (currentSeq === requestSeq) loading.value = false;
  }
}

function selectMode(next: PreviewMode) {
  if (next === 'internal' && !props.canViewPrice) return;
  if (mode.value === next) return;
  mode.value = next;
}

function handlePrint() {
  previewFrame.value?.contentWindow?.print();
}

function handleDownload() {
  if (!previewBlobUrl.value) return;
  const orderNum = props.orderNumber || props.orderId;
  const suffix = effectiveExternal.value
    ? t('procurement.printPreview.fileExternal')
    : t('procurement.printPreview.fileInternal');
  const link = document.createElement('a');
  link.href = previewBlobUrl.value;
  link.download = `${suffix}_${orderNum}.pdf`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

watch(
  () => [props.open, props.factoryId, props.orderId, mode.value, props.canViewPrice],
  ([isOpen], prev) => {
    if (!isOpen) {
      requestSeq += 1;
      revokePreviewUrl();
      errorMessage.value = '';
      loading.value = false;
      return;
    }
    if (prev && prev[1] !== props.factoryId) {
      revokePreviewUrl();
    }
    if (!props.canViewPrice && mode.value === 'internal') {
      mode.value = 'external';
      return;
    }
    void loadPreview();
  },
);

onBeforeUnmount(() => {
  requestSeq += 1;
  revokePreviewUrl();
});
</script>

<template>
  <UModal
    v-model:open="modalOpen"
    :title="t('procurement.printPreview.title')"
    :description="t('procurement.printPreview.description')"
    :ui="{ content: 'max-w-[960px] w-[92vw]', footer: 'justify-between', description: 'sr-only' }"
  >
    <template #body>
      <div class="preview-toolbar">
        <div class="mode-switch" role="group" :aria-label="t('procurement.printPreview.modeLabel')">
          <CompatButton
            :type="effectiveExternal ? 'primary' : 'default'"
            size="small"
            data-testid="po-preview-mode-external"
            @click="selectMode('external')"
          >
            {{ t('procurement.printPreview.modeExternal') }}
          </CompatButton>
          <CompatButton
            v-if="canViewPrice"
            :type="!effectiveExternal ? 'primary' : 'default'"
            size="small"
            data-testid="po-preview-mode-internal"
            @click="selectMode('internal')"
          >
            {{ t('procurement.printPreview.modeInternal') }}
          </CompatButton>
        </div>
        <span class="mode-hint">
          {{ effectiveExternal ? t('procurement.printPreview.hintExternal') : t('procurement.printPreview.hintInternal') }}
        </span>
      </div>

      <CompatAlert
        v-if="errorMessage"
        type="error"
        :closable="false"
        show-icon
        :title="errorMessage"
        class="mb-3"
      />

      <div class="preview-container">
        <USkeleton v-if="loading" class="h-[68vh] w-full" />
        <iframe
          v-else-if="previewBlobUrl"
          ref="previewFrame"
          :src="previewBlobUrl"
          :title="t('procurement.printPreview.title')"
          class="preview-frame"
          data-testid="po-print-preview-iframe"
        />
      </div>
    </template>

    <template #footer>
      <CompatButton @click="modalOpen = false">{{ t('procurement.printPreview.close') }}</CompatButton>
      <div class="footer-actions">
        <CompatButton
          icon="i-lucide-download"
          :disabled="!previewBlobUrl || loading"
          data-testid="po-preview-download"
          @click="handleDownload"
        >
          {{ t('procurement.printPreview.download') }}
        </CompatButton>
        <CompatButton
          type="primary"
          icon="i-lucide-printer"
          :disabled="!previewBlobUrl || loading"
          data-testid="po-preview-print"
          @click="handlePrint"
        >
          {{ t('procurement.printPreview.print') }}
        </CompatButton>
      </div>
    </template>
  </UModal>
</template>

<style scoped>
.preview-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}

.mode-switch {
  display: flex;
  gap: 8px;
}

.mode-hint {
  font-size: 12px;
  color: var(--cs-text-muted);
}

.preview-container {
  width: 100%;
  min-height: 68vh;
  border: 1px solid var(--cs-border);
  border-radius: 6px;
  overflow: hidden;
  background: var(--cs-surface-muted);
}

.preview-frame {
  width: 100%;
  height: 68vh;
  border: 0;
  display: block;
}

.footer-actions {
  display: flex;
  gap: 8px;
}
</style>
