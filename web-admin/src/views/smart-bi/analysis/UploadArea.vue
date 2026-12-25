<template>
  <div>
    <!-- P2-6 fix: 加载历史数据 + 延迟提示 (Python 冷启时 history 调用可能 >10s) -->
    <div v-if="historyLoading" style="text-align: center; padding: 60px 0;">
      <CompatIcon class="animate-spin" :size="32" icon="i-lucide-loader-circle" />
      <p style="color: var(--cs-muted); margin-top: 12px;">正在加载历史数据...</p>
      <p v-if="historyLoadingLong" style="color: var(--cs-warning); margin-top: 8px; font-size: 13px;">
        首次访问 Python 需要 5-15 秒冷启动,请稍候...
      </p>
      <CompatSkeleton :rows="4" animated style="margin-top: 24px; max-width: 600px; margin-left: auto; margin-right: auto;" />
    </div>

    <!-- 管理员：显示上传区域 -->
    <template v-else-if="canUpload">
      <div
        class="upload-dragger"
        :class="{ 'is-dragover': isDragging }"
        role="button"
        tabindex="0"
        @click="openFilePicker"
        @keydown.enter.prevent="openFilePicker"
        @keydown.space.prevent="openFilePicker"
        @dragover.prevent="isDragging = true"
        @dragleave.prevent="isDragging = false"
        @drop.prevent="handleDrop"
      >
        <input
          ref="fileInputRef"
          type="file"
          accept=".xlsx,.xls,.csv"
          class="upload-file-input"
          @change="handleInputChange"
        />
        <CompatIcon class="upload-icon" :size="48" icon="i-lucide-cloud-upload" />
        <div class="upload-text">
          拖拽 Excel 或 CSV 文件到此处或 <em>点击上传</em>
        </div>
        <div class="upload-tip">
          支持 .xlsx、.xls、.csv 格式，文件大小不超过 50MB
        </div>
        <div v-if="fileList.length > 0" class="upload-selected-file">
          {{ fileList[0].name }}
        </div>
      </div>

      <CompatButton
        v-if="fileList.length > 0"
        type="primary"
        size="large"
        icon="i-lucide-upload"
        :loading="uploading"
        @click="$emit('upload')"
        style="margin-top: 20px; width: 100%"
      >
        开始分析
      </CompatButton>
    </template>

    <!-- 只读用户：提示 -->
    <SmartBIEmptyState v-else type="read-only" :show-action="false" />
  </div>
</template>

<script setup lang="ts">
import { defineAsyncComponent, ref } from 'vue';
import { CompatButton, CompatIcon, CompatSkeleton } from '@/components/compat';
import type { SmartBIUploadFile, SmartBIUploadRawFile, SmartBIUploadUserFile } from './uploadTypes';

const SmartBIEmptyState = defineAsyncComponent(() => import('@/components/smartbi/SmartBIEmptyState.vue'));

const props = defineProps<{
  historyLoading: boolean;
  historyLoadingLong: boolean;
  canUpload: boolean;
  fileList: SmartBIUploadUserFile[];
  uploading: boolean;
  onFileChange: (file: SmartBIUploadFile) => void;
}>();

defineEmits<{
  (e: 'upload'): void;
}>();

const fileInputRef = ref<HTMLInputElement | null>(null);
const isDragging = ref(false);

function emitSelectedFile(raw: File) {
  const uploadRaw = Object.assign(raw, { uid: Date.now() }) as SmartBIUploadRawFile;
  const uploadFile: SmartBIUploadFile = {
    name: raw.name,
    size: raw.size,
    status: 'ready',
    uid: uploadRaw.uid,
    raw: uploadRaw,
  };
  props.onFileChange(uploadFile);
}

function openFilePicker() {
  fileInputRef.value?.click();
}

function handleInputChange(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (file) emitSelectedFile(file);
  input.value = '';
}

function handleDrop(event: DragEvent) {
  isDragging.value = false;
  const file = event.dataTransfer?.files?.[0];
  if (file) emitSelectedFile(file);
}
</script>

<style scoped>
.upload-dragger {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  border: 1px dashed var(--cs-border);
  border-radius: var(--cs-radius);
  background: var(--cs-surface);
  cursor: pointer;
  text-align: center;
  transition: border-color var(--cs-duration-fast) var(--cs-ease);
}
.upload-dragger:hover,
.upload-dragger.is-dragover {
  border-color: var(--cs-primary);
  background: var(--cs-primary-soft);
}
.upload-file-input {
  display: none;
}
.upload-icon {
  color: var(--cs-muted);
  margin-bottom: 12px;
}
.upload-text {
  color: var(--cs-text);
  font-size: 14px;
}
.upload-text em {
  color: var(--cs-primary);
  font-style: normal;
}
.upload-tip {
  margin-top: 8px;
  font-size: 12px;
  color: var(--cs-muted);
}
.upload-selected-file {
  margin-top: 10px;
  font-size: 13px;
  color: var(--cs-primary);
}
</style>
