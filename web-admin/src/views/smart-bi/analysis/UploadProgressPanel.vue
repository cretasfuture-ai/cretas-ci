<template>
  <div v-if="uploading" class="progress-section">
    <CompatProgress :percentage="progress" :status="status" :stroke-width="20" />
    <p class="progress-text">{{ progressText }}</p>

    <!-- 详细进度面板 -->
    <div v-if="sheets.length > 0" class="sheet-progress-panel">
      <div class="progress-header">
        <span><span class="section-badge section-badge--chart" aria-hidden="true"></span> Sheet 处理进度 ({{ completedCount }}/{{ totalCount }})</span>
        <CompatTag v-if="dictionaryHits > 0" type="success" size="small">
          字典命中: {{ dictionaryHits }}
        </CompatTag>
        <CompatTag v-if="llmAnalyzedFields > 0" type="warning" size="small">
          LLM分析: {{ llmAnalyzedFields }}
        </CompatTag>
      </div>

      <div class="sheet-progress-list">
        <div
          v-for="sheet in sheets"
          :key="sheet.sheetIndex"
          class="sheet-progress-item"
          :class="{ 'is-complete': sheet.status === 'complete', 'is-failed': sheet.status === 'failed' }"
        >
          <div class="sheet-name">
            <CompatIcon v-if="sheet.status === 'complete'" class="status-icon success" icon="i-lucide-circle-check" />
            <CompatIcon v-else-if="sheet.status === 'failed'" class="status-icon error" icon="i-lucide-circle-x" />
            <CompatIcon v-else class="status-icon loading animate-spin" icon="i-lucide-loader-circle" />
            {{ sheet.sheetName }}
          </div>
          <div class="sheet-stage">{{ sheet.stage }}</div>
          <div class="sheet-message">{{ sheet.message }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { CompatIcon, CompatProgress, CompatTag } from '@/components/compat';

interface SheetProgress {
  sheetIndex: number;
  sheetName: string;
  stage: string;
  message: string;
  status: 'pending' | 'processing' | 'complete' | 'failed';
}

defineProps<{
  uploading: boolean;
  progress: number;
  status: '' | 'success' | 'exception' | 'warning';
  progressText: string;
  sheets: SheetProgress[];
  completedCount: number;
  totalCount: number;
  dictionaryHits: number;
  llmAnalyzedFields: number;
}>();
</script>
