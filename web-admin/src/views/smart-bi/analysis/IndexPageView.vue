<template>
  <div class="index-page-view">
    <div class="index-header">
      <CompatIcon class="index-icon" icon="i-lucide-ticket" />
      <h2>报表目录</h2>
      <span class="index-count">共 {{ mappings.length }} 个报表</span>
    </div>

    <div class="index-list">
      <div
        v-for="(mapping, idx) in mappings"
        :key="mapping.index"
        class="index-item"
        :class="{ 'is-current': mapping.index === currentSheetIndex }"
        @click="$emit('navigate', mapping.index)"
      >
        <div class="item-number">{{ idx + 1 }}</div>
        <div class="item-content">
          <div class="item-name">{{ mapping.reportName }}</div>
          <div v-if="mapping.sheetName !== mapping.reportName" class="item-sheet">
            Sheet: {{ mapping.sheetName }}
          </div>
          <div v-if="mapping.description" class="item-description">
            <CompatIcon icon="i-lucide-info" />
            {{ mapping.description }}
          </div>
        </div>
        <CompatIcon class="item-arrow" icon="i-lucide-arrow-right" />
      </div>
    </div>

    <div class="index-footer">
      <CompatIcon icon="i-lucide-mouse-pointer-click" />
      <span>点击报表名称跳转到对应 Sheet</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { CompatIcon } from '@/components/compat';

interface IndexSheetMapping {
  index: number;
  reportName: string;
  sheetName: string;
  description?: string;
}

defineProps<{
  mappings: IndexSheetMapping[];
  currentSheetIndex: number;
}>();

defineEmits<{
  (e: 'navigate', index: number): void;
}>();
</script>
