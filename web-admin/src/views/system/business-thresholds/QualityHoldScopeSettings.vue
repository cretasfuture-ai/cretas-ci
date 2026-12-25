<!--
  QC-HOLD-SCOPE-CONFIG-1201: 关键控制点偏离分不出工序时扣到哪儿 (工厂开关 quality.ccp_deviation.hold_scope)。
  只经 QualityHoldSettingsController 读写; 后端写入与建厂 AI 是同一个 service 方法。
  通用阈值表里隐藏这个 key, 保证写入口只有这一处。
-->
<script setup lang="ts">
import { ref, watch } from 'vue';
import {
  CompatButton,
  CompatRadio,
  CompatRadioGroup,
  CompatTag,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import { useT } from '@/i18n-pilot/useT';
import {
  getQualityHoldSettings,
  updateQualityHoldSettings,
  type CcpDeviationHoldScope,
} from '@/api/qualityHoldSettings';

const props = defineProps<{ factoryId: string | null | undefined; canWrite: boolean }>();
const { t } = useT();
const { notify } = useSystemFeedback();

const OPTIONS: CcpDeviationHoldScope[] = ['WHOLE_PLAN', 'AFFECTED_BATCH_ONLY'];
const current = ref<CcpDeviationHoldScope | null>(null);
const draft = ref<CcpDeviationHoldScope | null>(null);
const defaultValue = ref<CcpDeviationHoldScope>('WHOLE_PLAN');
const loading = ref(false);
const saving = ref(false);

async function load() {
  if (!props.factoryId) return;
  loading.value = true;
  try {
    const data = await getQualityHoldSettings(props.factoryId);
    current.value = data.ccpDeviationHoldScope;
    draft.value = data.ccpDeviationHoldScope;
    defaultValue.value = data.ccpDeviationHoldScopeDefault;
  } catch (e) {
    // request 拦截器已弹错误提示, 这里只记录; 读不到就不显示选中值, 不猜默认
    console.error('[QualityHoldScopeSettings] load failed:', e);
  } finally {
    loading.value = false;
  }
}

async function save() {
  if (!props.factoryId || !props.canWrite || !draft.value) return;
  saving.value = true;
  try {
    const data = await updateQualityHoldSettings(props.factoryId, draft.value);
    current.value = data.ccpDeviationHoldScope;
    draft.value = data.ccpDeviationHoldScope;
    notify.success(t('quality.holdScope.saved'));
  } catch (e) {
    console.error('[QualityHoldScopeSettings] save failed:', e);
  } finally {
    saving.value = false;
  }
}

watch(() => props.factoryId, load, { immediate: true });
</script>

<template>
  <div class="hold-scope-card" :aria-busy="loading" data-testid="quality-hold-scope">
    <div v-if="loading" class="loading-overlay" aria-busy="true">
      <UIcon name="i-lucide-loader-circle" class="animate-spin" />
    </div>
    <div class="hold-scope-title">{{ t('quality.holdScope.title') }}</div>
    <div class="hold-scope-desc">{{ t('quality.holdScope.desc') }}</div>
    <CompatRadioGroup v-model="draft" :disabled="!canWrite">
      <CompatRadio v-for="opt in OPTIONS" :key="opt" :value="opt" :data-testid="'hold-scope-' + opt">
        {{ t('quality.holdScope.option.' + opt) }}
        <CompatTag v-if="opt === defaultValue" size="small" type="info">{{ t('quality.holdScope.defaultTag') }}</CompatTag>
      </CompatRadio>
    </CompatRadioGroup>
    <div v-if="draft === 'AFFECTED_BATCH_ONLY'" class="hold-scope-note">{{ t('quality.holdScope.affectedNote') }}</div>
    <div class="hold-scope-actions">
      <CompatButton
        v-if="canWrite"
        type="primary"
        size="small"
        :loading="saving"
        :disabled="!draft || draft === current"
        data-testid="hold-scope-save"
        @click="save"
      >
        {{ t('quality.holdScope.save') }}
      </CompatButton>
      <span v-else class="hold-scope-desc">{{ t('quality.holdScope.readonly') }}</span>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.hold-scope-card {
  position: relative;
  margin-bottom: 16px;
  padding: 12px 16px;
  border: 1px solid var(--cs-border);
  border-radius: 6px;
}
.loading-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgb(255 255 255 / 60%);
}
.hold-scope-title {
  font-weight: 600;
  margin-bottom: 4px;
}
.hold-scope-desc,
.hold-scope-note {
  color: var(--cs-muted);
  font-size: 13px;
  margin-bottom: 8px;
}
.hold-scope-actions {
  margin-top: 8px;
}
</style>
