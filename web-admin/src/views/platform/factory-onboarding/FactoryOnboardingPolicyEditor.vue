<template>
  <UCard variant="outline" class="policy-card" data-testid="factory-onboarding-policy-editor">
    <template #header>
      <div class="policy-head">
        <div>
          <strong>{{ t('factory.onboardingPolicy.title') }}</strong>
          <small>{{ t('factory.onboardingPolicy.subtitle') }} <code v-if="factoryId">{{ factoryId }}</code></small>
        </div>
        <CompatTag v-if="loaded" :type="canEdit ? 'warning' : 'info'" effect="plain">
          {{ canEdit ? t('factory.onboardingPolicy.editorRole') : t('factory.onboardingPolicy.readOnlyRole') }}
        </CompatTag>
      </div>
    </template>

    <CompatAlert v-if="error" type="error" :closable="false" show-icon data-testid="policy-load-error"
      :title="error" />
    <div v-if="!loaded && !error" class="policy-loading">{{ t('factory.onboardingPolicy.loading') }}</div>
    <template v-if="loaded && policy">
      <div class="policy-grid">
        <label>
          <span>{{ t('factory.onboardingPolicy.blendTolerance') }}</span>
          <CompatInputNumber v-model="draft.blendTolerancePp" :disabled="!editing || busy" :min="0.0001" :max="100" :precision="4" :controls="false" />
          <small>{{ t('factory.onboardingPolicy.percentagePoints') }}</small>
        </label>
        <label>
          <span>{{ t('factory.onboardingPolicy.costDeviation') }}</span>
          <CompatInputNumber v-model="draft.costVariancePercent" :disabled="!editing || busy" :min="0.01" :max="1000" :precision="2" :controls="false" />
          <small>%</small>
        </label>
        <div class="policy-fixed">
          <span>{{ t('factory.onboardingPolicy.ccpScope') }}</span>
          <strong>{{ t('factory.onboardingPolicy.ccpScopeValue') }}</strong>
          <small>{{ t('factory.onboardingPolicy.ccpScopeFixed') }}</small>
        </div>
      </div>
      <div class="policy-actions">
        <CompatButton v-if="canEdit && !editing" type="primary" plain data-testid="policy-edit" @click="beginEdit">
          {{ t('factory.onboardingPolicy.edit') }}
        </CompatButton>
        <template v-if="editing">
          <CompatButton :disabled="busy" @click="cancelEdit">{{ t('factory.onboardingPolicy.cancel') }}</CompatButton>
          <CompatButton type="primary" :loading="busy" data-testid="policy-save" @click="save">{{ t('factory.onboardingPolicy.save') }}</CompatButton>
        </template>
        <span v-if="savedMessage" role="status" class="policy-saved">{{ savedMessage }}</span>
      </div>
    </template>
  </UCard>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { CompatAlert, CompatButton, CompatInputNumber, CompatTag } from '@/components/compat'
import { useT } from '@/i18n-pilot/useT'
import { useAuthStore } from '@/store/modules/auth'
import { getOnboardingPolicy, updateOnboardingPolicy, type OnboardingPolicy } from '@/api/onboardingPolicy'
import { isFactoryPolicyEditor } from './factoryPolicyDefaults'

const props = defineProps<{ factoryId?: string }>()
const { t } = useT()
const authStore = useAuthStore()
const route = useRoute()
const factoryId = computed(() => props.factoryId || String(route.query.factoryId ?? authStore.factoryId ?? '').trim())
const canEdit = computed(() => isFactoryPolicyEditor(authStore.currentRole, authStore.isPlatform))
const loaded = ref(false)
const busy = ref(false)
const editing = ref(false)
const error = ref('')
const savedMessage = ref('')
const policy = ref<OnboardingPolicy | null>(null)
const draft = reactive({ blendTolerancePp: 2, costVariancePercent: 10 })
let requestGeneration = 0

function applyReadback(next: OnboardingPolicy): void {
  policy.value = next
  draft.blendTolerancePp = next.blendTolerancePp
  draft.costVariancePercent = next.costVariancePercent
}

async function load(generation = requestGeneration, targetFactoryId = factoryId.value): Promise<void> {
  loaded.value = false
  error.value = ''
  try {
    if (!targetFactoryId) throw new Error(t('factory.onboardingPolicy.factoryRequired'))
    const response = await getOnboardingPolicy(targetFactoryId)
    if (generation !== requestGeneration || targetFactoryId !== factoryId.value) return
    if (!response.data) throw new Error(t('factory.onboardingPolicy.missingResponse'))
    applyReadback(response.data)
    loaded.value = true
  } catch (cause) {
    if (generation !== requestGeneration || targetFactoryId !== factoryId.value) return
    // A failed GET is not a default: keep the editor closed and show the error.
    error.value = cause instanceof Error ? cause.message : t('factory.onboardingPolicy.loadFailed')
  }
}

function beginEdit(): void {
  if (!canEdit.value || !policy.value) return
  savedMessage.value = ''
  draft.blendTolerancePp = policy.value.blendTolerancePp
  draft.costVariancePercent = policy.value.costVariancePercent
  editing.value = true
}

function cancelEdit(): void {
  if (policy.value) applyReadback(policy.value)
  editing.value = false
}

async function save(): Promise<void> {
  if (!canEdit.value || !editing.value || !Number.isFinite(draft.blendTolerancePp) || !Number.isFinite(draft.costVariancePercent)) return
  const generation = requestGeneration
  const targetFactoryId = factoryId.value
  if (!targetFactoryId) return
  busy.value = true
  savedMessage.value = ''
  try {
    const response = await updateOnboardingPolicy(targetFactoryId, {
      blendTolerancePp: draft.blendTolerancePp,
      costVariancePercent: draft.costVariancePercent,
      ccpAffectedBatchImmutable: true,
    })
    if (generation !== requestGeneration || targetFactoryId !== factoryId.value) return
    if (!response.data) throw new Error(t('factory.onboardingPolicy.missingResponse'))
    applyReadback(response.data)
    editing.value = false
    savedMessage.value = t('factory.onboardingPolicy.saved')
  } catch (cause) {
    if (generation !== requestGeneration || targetFactoryId !== factoryId.value) return
    error.value = cause instanceof Error ? cause.message : t('factory.onboardingPolicy.saveFailed')
  } finally {
    if (generation === requestGeneration) busy.value = false
  }
}

watch(factoryId, (next, previous) => {
  if (next === previous && loaded.value) return
  requestGeneration += 1
  loaded.value = false
  editing.value = false
  busy.value = false
  error.value = ''
  savedMessage.value = ''
  policy.value = null
  draft.blendTolerancePp = 2
  draft.costVariancePercent = 10
  void load(requestGeneration, next)
}, { immediate: true })
</script>

<style scoped>
.policy-card { max-width: 920px; margin: 18px auto; }
.policy-head, .policy-actions { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.policy-head strong, .policy-head small { display: block; }
.policy-head small { margin-top: 4px; color: var(--el-text-color-secondary); font-size: 12px; }
.policy-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.policy-grid label, .policy-fixed { display: flex; min-height: 100px; flex-direction: column; justify-content: center; gap: 6px; padding: 12px; border: 1px solid var(--el-border-color-lighter); border-radius: 8px; }
.policy-grid label > span, .policy-fixed > span { color: var(--el-text-color-secondary); font-size: 12px; }
.policy-grid label small, .policy-fixed small { color: var(--el-text-color-secondary); font-size: 11px; }
.policy-fixed strong { color: var(--el-color-warning-dark-2); font-size: 14px; }
.policy-actions { align-items: center; margin-top: 16px; }
.policy-saved { color: var(--el-color-success); font-size: 12px; }
.policy-loading { color: var(--el-text-color-secondary); }
@media (max-width: 700px) { .policy-grid { grid-template-columns: 1fr; } }
</style>
