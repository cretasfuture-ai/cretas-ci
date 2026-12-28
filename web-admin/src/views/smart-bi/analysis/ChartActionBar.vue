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
      {{ t('common.sbi.excel.shuffleCharts') }}
    </CompatButton>
    <CompatButton
      size="small"
      type="success"
      plain
      icon="i-lucide-download"
      @click="$emit('export-excel')"
    >
      {{ t('common.sbi.excel.exportExcel') }}
    </CompatButton>
    <CompatButton
      size="small"
      type="warning"
      plain
      icon="i-lucide-file-text"
      @click="$emit('export-pdf')"
    >
      {{ t('common.sbi.excel.exportPdf') }}
    </CompatButton>
    <span class="chart-count-hint">{{ t('common.sbi.excel.chartCount', { count: chartCount }) }}</span>
    <!-- P2: Layout mode toggle -->
    <CompatRadioGroup
      :model-value="layoutMode"
      @update:model-value="(v: unknown) => $emit('update:layoutMode', v as LayoutMode)"
      size="small"
      style="margin-left: auto;"
    >
      <CompatRadioButton value="compact">{{ t('common.sbi.excel.modeCompact') }}</CompatRadioButton>
      <CompatRadioButton value="comfortable">{{ t('common.sbi.excel.modeComfortable') }}</CompatRadioButton>
      <CompatRadioButton value="presentation">{{ t('common.sbi.excel.modePresentation') }}</CompatRadioButton>
    </CompatRadioGroup>
  </div>
</template>

<script setup lang="ts">
import { CompatButton, CompatRadioButton, CompatRadioGroup } from '@/components/compat';
import { useT } from '@/i18n-pilot/useT';

const { t } = useT();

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
