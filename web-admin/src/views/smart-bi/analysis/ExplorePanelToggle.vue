<template>
  <div v-if="visible" class="explore-panel-toggle">
    <CompatButton size="small" text icon="i-lucide-sliders-horizontal" @click="$emit('toggle')">
      {{ expanded ? t('common.sbi.excel.collapseExplore') : t('common.sbi.excel.expandExplore') }}
      <CompatBadge v-if="selectedCount" :value="selectedCount" type="primary" />
    </CompatButton>
  </div>
</template>

<script setup lang="ts">
import { CompatBadge, CompatButton } from '@/components/compat';
import { useT } from '@/i18n-pilot/useT';

const { t } = useT();

defineProps<{
  visible: boolean;
  expanded: boolean;
  selectedCount: number;
}>();

defineEmits<{
  (e: 'toggle'): void;
}>();
</script>
