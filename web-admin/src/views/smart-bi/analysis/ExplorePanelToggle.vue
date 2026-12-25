<template>
  <div v-if="visible" class="explore-panel-toggle">
    <CompatButton size="small" text icon="i-lucide-sliders-horizontal" @click="$emit('toggle')">
      {{ expanded ? '收起探索面板' : '展开探索面板' }}
      <CompatBadge v-if="selectedCount" :value="selectedCount" type="primary" />
    </CompatButton>
  </div>
</template>

<script setup lang="ts">
import { CompatBadge, CompatButton } from '@/components/compat';

defineProps<{
  visible: boolean;
  expanded: boolean;
  selectedCount: number;
}>();

defineEmits<{
  (e: 'toggle'): void;
}>();
</script>
