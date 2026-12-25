<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue';
import {
  CompatAlert,
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatEmpty,
  CompatSkeleton,
} from '@/components/compat';
import { listAttachments, getAttachmentDownloadUrl, getBusinessFileUrl } from '@/api/attachment';
import { formatBusinessDateTime } from '../salesOrderGuards';

const props = defineProps<{
  factoryId: string; deliveryId: string; photoUrls: string[];
  signedByName: string; signedAt: string; remark: string;
}>();
const loading = ref(false);
const error = ref('');
const photos = ref<{ name: string; url: string }[]>([]);
const failedIndexes = ref<Record<number, boolean>>({});
const previewOpen = ref(false);
const previewIndex = ref(0);
const previewPhoto = computed(() => photos.value[previewIndex.value] ?? null);
let version = 0;
onBeforeUnmount(() => { ++version; });

function markFailed(index: number) {
  failedIndexes.value = { ...failedIndexes.value, [index]: true };
}

function openPreview(index: number) {
  if (failedIndexes.value[index]) return;
  previewIndex.value = index;
  previewOpen.value = true;
}

async function load() {
  const requestVersion = ++version;
  loading.value = true; error.value = ''; photos.value = []; failedIndexes.value = {}; previewOpen.value = false;
  try {
    if (!props.factoryId || !props.deliveryId) throw new Error('missing context');
    if (!props.photoUrls.length) return;
    const result = await listAttachments('SHIPMENT', props.deliveryId, props.factoryId);
    if (!result.success) throw new Error('attachment query failed');
    const saved = props.photoUrls.map(url => result.data.find(a =>
      a.fileUrl === url && a.factoryId === props.factoryId && a.entityId === props.deliveryId
      && a.entityType === 'SHIPMENT' && a.fileCategory === 'SIGNATURE',
    ));
    const loaded = await Promise.all(saved.map(async (attachment, index) => {
      if (!attachment) {
        const stored = props.photoUrls[index];
        if (!stored?.includes('/images/signatures/')) throw new Error('saved receipt attachment missing');
        const base = `/${encodeURIComponent(props.factoryId)}/sales/deliveries/${encodeURIComponent(props.deliveryId)}`;
        const url = await getBusinessFileUrl(`${base}/signature-photos/${index}/download-url`);
        if (!url) throw new Error('preview link unavailable');
        return { name: '', url };
      }
      const response = await getAttachmentDownloadUrl(attachment.id, props.factoryId);
      if (!response.success || !response.data.url) throw new Error('preview link unavailable');
      return { name: attachment.fileName, url: response.data.url };
    }));
    if (version === requestVersion) photos.value = loaded;
  } catch (failure: unknown) {
    if (version === requestVersion) {
      const body = failure as { response?: { data?: { message?: string } } };
      error.value = body?.response?.data?.message || '签收凭证加载失败，请重试；仍无法查看时请联系管理员核对附件权限和已保存照片。';
    }
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}
onMounted(load);
</script>

<template>
  <section aria-label="已保存的签收凭证">
    <CompatDescriptions :column="1" border>
      <CompatDescriptionsItem label="签收人">{{ signedByName || '未记录' }}</CompatDescriptionsItem>
      <CompatDescriptionsItem label="签收时间">{{ signedAt ? formatBusinessDateTime(signedAt) : '未记录' }}</CompatDescriptionsItem>
      <CompatDescriptionsItem label="签收备注">{{ remark || '无' }}</CompatDescriptionsItem>
    </CompatDescriptions>
    <CompatSkeleton v-if="loading" :rows="2" animated />
    <CompatAlert v-else-if="error" :title="error" type="error" :closable="false" show-icon />
    <CompatEmpty v-else-if="!photos.length" description="尚未保存签收照片" :image-size="60" />
    <div v-else class="receipt-photos">
      <figure v-for="(photo, index) in photos" :key="index">
        <span v-if="failedIndexes[index]" role="alert" class="receipt-photo-error">凭证图片无法显示，请重试</span>
        <button v-else type="button" class="receipt-photo-trigger" @click="openPreview(index)">
          <img
            :src="photo.url"
            :alt="photo.name"
            class="receipt-photo-img object-contain"
            @error="markFailed(index)"
          />
        </button>
        <figcaption>{{ photo.name }}</figcaption>
      </figure>
    </div>
    <CompatButton v-if="error || photos.length" @click="load" :loading="loading">重新加载凭证</CompatButton>
    <CompatDialog v-model="previewOpen" :title="previewPhoto?.name || undefined" width="800px">
      <div v-if="previewPhoto" class="receipt-preview-body">
        <img :src="previewPhoto.url" :alt="previewPhoto.name" class="receipt-preview-img object-contain" />
        <div v-if="photos.length > 1" class="receipt-preview-thumbs">
          <button
            v-for="(photo, index) in photos"
            :key="index"
            type="button"
            class="receipt-thumb-btn"
            :class="{ 'is-active': index === previewIndex }"
            :aria-current="index === previewIndex ? 'true' : undefined"
            @click="previewIndex = index"
          >
            <img :src="photo.url" :alt="photo.name" class="receipt-thumb-img object-contain" />
          </button>
        </div>
      </div>
    </CompatDialog>
  </section>
</template>

<style scoped>
.receipt-photos { display: flex; flex-wrap: wrap; gap: 12px; margin: 16px 0; }
figure { margin: 0; max-width: 100%; }
.receipt-photo-trigger { padding: 0; border: 1px solid var(--cs-border); border-radius: 6px; background: transparent; cursor: zoom-in; display: block; overflow: hidden; }
.receipt-photo-trigger:focus-visible { outline: 2px solid var(--cs-primary); outline-offset: 2px; }
.receipt-photo-img { width: 220px; height: 160px; max-width: 100%; object-fit: contain; display: block; }
.receipt-photo-error { display: flex; align-items: center; justify-content: center; width: 220px; height: 160px; max-width: 100%; border: 1px dashed var(--cs-border); border-radius: 6px; color: var(--cs-muted); font-size: 12px; padding: 8px; text-align: center; }
.receipt-preview-body { display: flex; flex-direction: column; align-items: center; gap: 12px; }
.receipt-preview-img { max-width: 100%; max-height: 65vh; object-fit: contain; display: block; }
.receipt-preview-thumbs { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; }
.receipt-thumb-btn { padding: 2px; border: 1px solid var(--cs-border); border-radius: 4px; background: transparent; cursor: pointer; }
.receipt-thumb-btn.is-active { border-color: var(--cs-primary); }
.receipt-thumb-img { width: 56px; height: 42px; object-fit: contain; display: block; }
figcaption { overflow-wrap: anywhere; font-size: 12px; color: var(--cs-muted); }
</style>
