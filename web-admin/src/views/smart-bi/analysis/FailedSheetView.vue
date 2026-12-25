<template>
  <div class="failed-sheet-view">
    <CompatResult icon="error" title="Sheet 处理失败" :sub-title="message">
      <template #extra>
        <CompatButton
          v-if="canRetry"
          type="primary"
          :loading="retrying"
          @click="$emit('retry')"
        >
          {{ retrying ? '重试中...' : '重新处理' }}
        </CompatButton>
        <CompatText v-else type="info" style="margin-top: 8px">
          该 Sheet 未生成上传记录，请重新上传整个文件
        </CompatText>
      </template>
    </CompatResult>
  </div>
</template>

<script setup lang="ts">
import { CompatButton, CompatResult, CompatText } from '@/components/compat';
defineProps<{
  message: string;
  canRetry: boolean;
  retrying: boolean;
}>();

defineEmits<{
  (e: 'retry'): void;
}>();
</script>
