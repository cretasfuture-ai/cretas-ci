<template>
  <div v-if="visible" class="demo-cache-banner">
    <div class="cache-banner-left">
      <CompatIcon icon="i-lucide-circle-check" />
      <span>已从缓存加载「{{ fileName }}」的分析结果，无需等待</span>
    </div>
    <CompatButton type="primary" link size="small" icon="i-lucide-refresh-cw" @click="$emit('refresh')">
      从服务器刷新
    </CompatButton>
  </div>
</template>

<script setup lang="ts">
import { CompatButton, CompatIcon } from '@/components/compat';

defineProps<{
  visible: boolean;
  fileName: string;
}>();

defineEmits<{
  (e: 'refresh'): void;
}>();
</script>
