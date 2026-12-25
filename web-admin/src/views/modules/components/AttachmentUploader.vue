<script setup lang="ts">
import { useT } from '@/i18n-pilot/useT';
/**
 * AttachmentUploader — 附件上传组件
 * 支持单文件 / 多文件上传
 */
import { ref, computed, watch } from 'vue'
import { useModulesFeedback } from '../modulesFeedback'
import { CompatButton } from '@/components/compat'

const { t: localize } = useT();
const { notify } = useModulesFeedback();

interface UploadedEntry {
  uid: number;
  name: string;
  url: string;
  status: 'success' | 'uploading' | 'error';
  size: number;
}

const props = defineProps<{
  modelValue: string | string[]
  factoryId: string
  accept?: string
  maxSize?: number   // MB, default 10
  maxCount?: number  // default 1
  readonly?: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string | string[]]
}>()

// Derived
const isMultiple = computed(() => (props.maxCount ?? 1) > 1)
const uploadAction = computed(() => `/api/mobile/${props.factoryId}/upload`)
const uploadHeaders = computed(() => {
  const token = localStorage.getItem('cretas_access_token')
  return token ? { Authorization: `Bearer ${token}` } : {}
})

const fileInputRef = ref<HTMLInputElement | null>(null)
const uploading = ref(false)
let nextUid = 1

// Build file list from modelValue for display
const fileList = ref<UploadedEntry[]>(buildFileList())

watch(() => props.modelValue, () => {
  fileList.value = buildFileList()
})

function buildFileList(): UploadedEntry[] {
  const val = props.modelValue
  if (!val) return []
  const urls = Array.isArray(val) ? val : [val]
  return urls.filter(Boolean).map((url) => ({
    uid: nextUid++,
    name: extractFileName(url),
    url,
    status: 'success',
    size: 0,
  }))
}

function extractFileName(url: string): string {
  try {
    return decodeURIComponent(url.split('/').pop() || url)
  } catch {
    return url
  }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function triggerFileSelect() {
  if (props.readonly || uploading.value) return
  fileInputRef.value?.click()
}

function emitCurrentUrls() {
  const urls = fileList.value
    .filter((f) => f.status === 'success' && f.url)
    .map((f) => f.url)
  emit('update:modelValue', isMultiple.value ? urls : (urls[0] || ''))
}

function removeFile(uid: number) {
  fileList.value = fileList.value.filter((f) => f.uid !== uid)
  emitCurrentUrls()
}

async function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  if (!files.length) return

  const maxMB = props.maxSize ?? 10
  const maxCount = props.maxCount ?? 1
  const remaining = isMultiple.value ? Math.max(0, maxCount - fileList.value.length) : 1
  const selected = files.slice(0, remaining)

  for (const rawFile of selected) {
    if (rawFile.size > maxMB * 1024 * 1024) {
      notify.error(localize('common.attachmentuploader.text_3c9b8bf39981', { max: maxMB }))
      continue
    }
    uploading.value = true
    try {
      const formData = new FormData()
      formData.append('file', rawFile)
      const response = await fetch(uploadAction.value, {
        method: 'POST',
        headers: uploadHeaders.value,
        body: formData,
      })
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      const res = (await response.json()) as Record<string, unknown>
      let url: string | undefined
      if (res.success && res.data) {
        url = (res.data as Record<string, unknown>).url as string
      } else if (res.url) {
        url = res.url as string
      }
      if (!url) {
        notify.error(localize('common.attachmentuploader.text_0906f4751bbe'))
        continue
      }
      const entry: UploadedEntry = {
        uid: nextUid++,
        name: rawFile.name || extractFileName(url),
        url,
        status: 'success',
        size: rawFile.size,
      }
      fileList.value = isMultiple.value ? [...fileList.value, entry] : [entry]
      emitCurrentUrls()
    } catch {
      notify.error(localize('common.attachmentuploader.text_9a5fc6f32695'))
    } finally {
      uploading.value = false
    }
  }
}
</script>

<template>
  <div class="attachment-uploader">
    <input
      ref="fileInputRef"
      type="file"
      hidden
      :accept="accept"
      :multiple="isMultiple"
      :disabled="readonly"
      @change="handleFileChange"
    />
    <CompatButton v-if="!readonly" size="small" icon="i-lucide-upload" :loading="uploading" @click="triggerFileSelect">
      {{ localize('common.attachmentuploader.text_61058d5170cd') }}
    </CompatButton>
    <div v-if="!readonly" class="upload-tip">
      <span v-if="accept">{{ localize('common.attachmentuploader.text_2ae1880b2ade', { formats: accept }) }}</span>
      <span>{{ localize('common.attachmentuploader.text_93a963efaede', { size: maxSize ?? 10 }) }}</span>
      <span v-if="isMultiple">{{ localize('common.attachmentuploader.text_9659b49d211b', { count: maxCount }) }}</span>
    </div>
    <ul v-if="fileList.length" class="upload-file-list">
      <li v-for="item in fileList" :key="item.uid" class="upload-file-item">
        <a :href="item.url" target="_blank" rel="noopener noreferrer" class="upload-file-link">{{ item.name }}</a>
        <span v-if="item.size > 0" class="upload-file-size">{{ formatSize(item.size) }}</span>
        <CompatButton v-if="!readonly" text size="small" icon="i-lucide-x" @click="removeFile(item.uid)" />
      </li>
    </ul>
  </div>
</template>

<style scoped>
.attachment-uploader {
  width: 100%;
}
.upload-tip {
  margin-top: 6px;
  font-size: 12px;
  color: var(--cs-muted);
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.upload-file-list {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.upload-file-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.upload-file-link {
  color: var(--cs-primary);
  text-decoration: none;
}
.upload-file-link:hover {
  text-decoration: underline;
}
.upload-file-size {
  color: var(--cs-muted);
  font-size: 12px;
}
</style>
