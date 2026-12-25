<template>
  <div v-if="filter" class="chart-filter-bar">
    <CompatIcon icon="i-lucide-filter" />
    <span>过滤: {{ filter.dimension }} = <strong>{{ filter.value }}</strong></span>
    <CompatButton type="primary" link size="small" @click="$emit('clear')">清除过滤</CompatButton>
  </div>
</template>

<script setup lang="ts">
import { CompatButton, CompatIcon } from '@/components/compat';

defineProps<{
  filter: { dimension: string; value: string } | null;
}>();

defineEmits<{
  (e: 'clear'): void;
}>();
</script>
