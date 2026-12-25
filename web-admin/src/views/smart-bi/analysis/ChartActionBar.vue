<template>
  <div class="chart-action-bar">
    <CompatButton
      size="small"
      type="primary"
      plain
      icon="i-lucide-refresh-cw"
      :loading="refreshAllLoading"
      @click="$emit('refresh-all')"
    >
      换一批图表
    </CompatButton>
    <CompatButton
      size="small"
      type="success"
      plain
      icon="i-lucide-download"
      @click="$emit('export-excel')"
    >
      导出 Excel
    </CompatButton>
    <CompatButton
      size="small"
      type="warning"
      plain
      icon="i-lucide-file-text"
      @click="$emit('export-pdf')"
    >
      导出 PDF
    </CompatButton>
    <span class="chart-count-hint">{{ chartCount }} 个图表</span>
    <!-- P2: Layout mode toggle -->
    <CompatRadioGroup
      :model-value="layoutMode"
      @update:model-value="(v: unknown) => $emit('update:layoutMode', v as LayoutMode)"
      size="small"
      style="margin-left: auto;"
    >
      <CompatRadioButton value="compact">紧凑</CompatRadioButton>
      <CompatRadioButton value="comfortable">舒适</CompatRadioButton>
      <CompatRadioButton value="presentation">演示</CompatRadioButton>
    </CompatRadioGroup>
  </div>
</template>

<script setup lang="ts">
import { CompatButton, CompatRadioButton, CompatRadioGroup } from '@/components/compat';

type LayoutMode = 'compact' | 'comfortable' | 'presentation';

defineProps<{
  refreshAllLoading: boolean;
  chartCount: number;
  layoutMode: LayoutMode;
}>();

defineEmits<{
  (e: 'refresh-all'): void;
  (e: 'export-excel'): void;
  (e: 'export-pdf'): void;
  (e: 'update:layoutMode', mode: LayoutMode): void;
}>();
</script>
