<script setup lang="ts">
import { CompatButton } from '@/components/compat';
import { i18n } from '@/i18n';
import type { WriteNotAllowed } from '@/api/smartbi/intent-chat';

withDefaults(defineProps<{
  message: string;
  result: WriteNotAllowed;
  canNavigate?: boolean;
  inQuery?: boolean;
}>(), { canNavigate: true });
defineEmits<{ operate: [] }>();
const { t } = i18n.global;
</script>

<template>
  <div class="ai-read-only-write-notice" data-testid="ai-read-only-write-notice">
    <div>{{ message }}</div>
    <template v-if="canNavigate && result.destination === 'WEB_AI_OPERATE'">
      <CompatButton v-if="inQuery" type="primary" plain @click="$emit('operate')">
        {{ t('common.ask.goOperate') }}
      </CompatButton>
      <a v-else class="ai-operate-link" href="/smart-bi/query?operate=1">
        {{ t('common.ask.goOperate') }}
      </a>
    </template>
  </div>
</template>

<style scoped>
.ai-read-only-write-notice {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  font-size: 16px;
  line-height: 1.5;
}
.ai-read-only-write-notice :deep(button),
.ai-operate-link {
  min-height: 44px;
}
.ai-operate-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0 15px;
  border-radius: var(--cs-radius-sm);
  border: 1px solid var(--cs-primary);
  color: var(--cs-primary);
  background: var(--cs-primary-soft);
  text-decoration: none;
  font-size: 14px;
  font-weight: 500;
}
.ai-operate-link:hover {
  background: var(--cs-primary);
  color: var(--cs-surface);
}
</style>
