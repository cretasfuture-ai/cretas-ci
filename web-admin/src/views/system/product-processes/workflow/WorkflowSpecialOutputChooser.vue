<template>
  <CompatDialog
    :model-value="visible"
    :title="t('production.workflow_ui.special_chooser_title')"
    width="520px"
    append-to-body
    data-testid="special-output-chooser"
    @update:model-value="(value: boolean) => emit('update:visible', value)"
  >
    <p class="chooser-lead">
      {{ t('production.workflow_ui.special_chooser_lead') }}
    </p>
    <ul class="chooser-list">
      <li v-for="option in options" :key="option.kind">
        <button
          type="button"
          class="chooser-option"
          :data-testid="`special-output-${option.kind}`"
          @click="emit('choose', option.kind)"
        >
          <span class="chooser-option__badge" aria-hidden="true">{{ option.badge }}</span>
          <span class="chooser-option__text">
            <span class="chooser-option__title">{{ t(`production.workflow_ui.special_opt_${option.kind}_title`) }}</span>
            <span class="chooser-option__desc">{{ t(`production.workflow_ui.special_opt_${option.kind}_desc`) }}</span>
          </span>
        </button>
      </li>
    </ul>
    <template #footer>
      <CompatButton data-testid="special-output-cancel" @click="emit('update:visible', false)">{{ t('production.workflow_ui.cancel') }}</CompatButton>
    </template>
  </CompatDialog>
</template>

<script setup lang="ts">
import { CompatButton, CompatDialog } from '@/components/compat';
import { useT } from '@/i18n-pilot/useT';
import type { SpecialOutputKind } from './workflowSpecialOutputs';
import { SPECIAL_OUTPUT_OPTIONS } from './workflowSpecialOutputs';

const { t } = useT();

defineProps<{ visible: boolean }>();
const emit = defineEmits<{
  'update:visible': [visible: boolean];
  choose: [kind: SpecialOutputKind];
}>();

const options = SPECIAL_OUTPUT_OPTIONS;
</script>

<style scoped>
.chooser-lead { margin: 0 0 12px; color: #667085; font-size: 13px; line-height: 1.6; }
.chooser-list { display: flex; flex-direction: column; gap: 10px; margin: 0; padding: 0; list-style: none; }
.chooser-option {
  display: flex; align-items: flex-start; gap: 12px; width: 100%;
  padding: 12px; border: 1px solid #dfe6f2; border-radius: 10px; background: #fff;
  cursor: pointer; text-align: left;
}
.chooser-option:hover { border-color: var(--cs-primary); background: #f5faff; }
.chooser-option:focus-visible { outline: 2px solid #1b65a8; outline-offset: 2px; }
.chooser-option__badge {
  flex: none; display: grid; place-items: center; width: 30px; height: 30px;
  border-radius: 8px; background: #eef4ff; color: #1b65a8; font-weight: 700;
}
.chooser-option__text { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.chooser-option__title { color: #1f2d3d; font-size: 14px; font-weight: 700; }
.chooser-option__desc { color: #667085; font-size: 12px; line-height: 1.55; }
</style>
