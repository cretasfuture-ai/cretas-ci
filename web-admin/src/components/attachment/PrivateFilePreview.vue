<template>
  <CompatDialog v-model="visible" :title="name" width="min(680px, 90vw)" @close="reset">
    <p v-if="loading" role="status">{{ t('common.attachmentlist.previewLoading') }}</p>
    <CompatAlert v-else-if="error" type="warning" :title="error" :closable="false" />
    <template v-else-if="visible && url">
      <template v-if="kind === 'image'">
        <button type="button" class="image-zoom" @click.stop="openImageViewer">
          <img :src="url" :alt="name" class="private-file-media private-file-img" @error="handleImageError" />
        </button>
      </template>
      <video v-else-if="kind === 'video'" :src="url" controls class="private-file-media" @error="showMediaError" />
      <audio v-else-if="kind === 'audio'" :src="url" controls class="private-file-media" @error="showMediaError" />
      <template v-else-if="kind === 'pdf'">
        <iframe :src="url" :title="name" class="private-file-pdf" referrerpolicy="no-referrer" />
        <a :href="url" target="_blank" rel="noopener noreferrer">{{ t('common.attachmentlist.previewOpen') }}</a>
      </template>
      <a v-else :href="url" target="_blank" rel="noopener noreferrer">{{ t('common.attachmentlist.previewOpen') }}</a>
    </template>
  </CompatDialog>
  <CompatDialog v-model="previewOpen" :title="name" fullscreen append-to-body>
    <div class="private-file-lightbox">
      <img v-if="url" :src="url" :alt="name" class="private-file-lightbox-img" @error="handleImageError" />
    </div>
  </CompatDialog>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from 'vue';
import { useT } from '@/i18n-pilot/useT';
import { CompatAlert, CompatDialog } from '@/components/compat';

const { t } = useT();
const visible = ref(false);
const previewOpen = ref(false);
const loading = ref(false);
const url = ref('');
const name = ref('');
const error = ref('');
const kind = ref<'image' | 'video' | 'audio' | 'pdf' | 'document'>('document');
let requestVersion = 0;
let resolveCurrentUrl: (() => Promise<string>) | undefined;
let imageResolvedAt = 0;
let imageRetried = false;
let refreshingImage = false;
const IMAGE_LINK_TTL_MS = 300_000;

function reset() {
  requestVersion += 1;
  resolveCurrentUrl = undefined;
  imageResolvedAt = 0;
  imageRetried = false;
  refreshingImage = false;
  previewOpen.value = false;
  url.value = '';
  error.value = '';
  loading.value = false;
}

function showMediaError() {
  previewOpen.value = false;
  url.value = '';
  error.value = t('common.attachmentlist.previewUnavailable');
}

async function refreshImage(afterError: boolean) {
  if (!resolveCurrentUrl || refreshingImage) return;
  const version = requestVersion;
  const previousUrl = url.value;
  refreshingImage = true;
  try {
    const refreshed = await resolveCurrentUrl();
    if (version !== requestVersion) return;
    if (refreshed && (!afterError || refreshed !== previousUrl)) {
      url.value = refreshed;
      imageResolvedAt = Date.now();
      return;
    }
    showMediaError();
  } catch {
    if (version === requestVersion) showMediaError();
  } finally {
    if (version === requestVersion) refreshingImage = false;
  }
}

async function openImageViewer() {
  if (refreshingImage) return;
  const version = requestVersion;
  if (Date.now() - imageResolvedAt >= IMAGE_LINK_TTL_MS) {
    imageRetried = false;
    await refreshImage(false);
    await nextTick();
  }
  if (version === requestVersion && url.value) previewOpen.value = true;
}

function handleImageError() {
  if (refreshingImage) return;
  if (imageRetried) {
    showMediaError();
    return;
  }
  imageRetried = true;
  void refreshImage(true);
}

async function open(fileName: string, fileKind: typeof kind.value, resolveUrl: () => Promise<string>) {
  reset();
  resolveCurrentUrl = resolveUrl;
  const version = requestVersion;
  name.value = fileName;
  kind.value = fileKind;
  loading.value = true;
  visible.value = true;
  try {
    const resolved = await resolveUrl();
    if (version !== requestVersion) return;
    if (!resolved) {
      showMediaError();
      return;
    }
    url.value = resolved;
    imageResolvedAt = Date.now();
  } catch (failure: unknown) {
    if (version !== requestVersion) return;
    error.value = failure instanceof Error && failure.message
      ? failure.message : t('common.attachmentlist.previewUnavailable');
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}

onBeforeUnmount(reset);
defineExpose({ open });
</script>

<style scoped>
.image-zoom {
  display: block;
  width: 100%;
  padding: 0;
  border: 0;
  background: none;
  cursor: zoom-in;
}
.private-file-media {
  display: block;
  width: 100%;
  max-height: 65vh;
}
.private-file-img {
  object-fit: contain;
}
.private-file-lightbox {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: calc(100vh - 96px);
}
.private-file-lightbox-img {
  max-width: 100%;
  max-height: calc(100vh - 96px);
  object-fit: contain;
}
.private-file-pdf {
  width: 100%;
  height: 65vh;
  border: 0;
}
</style>
