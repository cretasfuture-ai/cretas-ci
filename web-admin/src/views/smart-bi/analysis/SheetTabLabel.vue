<template>
  <span class="custom-tab-label" :class="{ 'is-index': isIndex, 'is-failed': !success }">
    <CompatIcon v-if="!success" color="var(--cs-danger)" icon="i-lucide-triangle-alert" />
    <CompatIcon v-else-if="isIndex" icon="i-lucide-list" />
    <CompatIcon v-else icon="i-lucide-file-text" />
    <span>{{ displayName }}</span>
    <CompatTag v-if="!success" size="small" type="danger">失败</CompatTag>
    <CompatTag v-else-if="!isIndex" size="small" type="info">{{ savedRows }}行</CompatTag>
  </span>
</template>

<script setup lang="ts">
import { CompatIcon, CompatTag } from '@/components/compat';

defineProps<{
  isIndex: boolean;
  success: boolean;
  displayName: string;
  savedRows: number;
}>();
</script>
