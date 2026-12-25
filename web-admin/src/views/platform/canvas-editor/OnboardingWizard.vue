<!-- OnboardingWizard.vue -->
<template>
  <div class="onboarding">
    <div class="onboarding-body">
      <!-- Left: Steps + Content -->
      <div class="onboarding-main">
        <CompatSteps :active="step - 1" finish-status="success" align-center style="margin-bottom:24px">
          <CompatStep title="选择模板" />
          <CompatStep title="调整模块" />
          <CompatStep title="流程确认" />
          <CompatStep title="审核发布" />
        </CompatSteps>

        <OnboardingStep1Template v-if="step === 1" :factory-id="factoryId" v-model:selected="state.selectedTemplate" />
        <OnboardingStep2Modules v-else-if="step === 2" :factory-id="factoryId" v-model:modules="state.enabledModules" />
        <OnboardingStep3Workflows v-else-if="step === 3" :factory-id="factoryId" :modules="state.enabledModules" />
        <OnboardingStep4Review v-else-if="step === 4" :factory-id="factoryId" :state="state" />

        <div class="onboarding-nav">
          <CompatButton v-if="step > 1" @click="step--">上一步</CompatButton>
          <CompatButton v-if="step < 4" type="primary" :disabled="!canNext" @click="nextStep">
            下一步 →
          </CompatButton>
 <CompatButton v-if="step === 4" type="success" @click="finish">提交发布 </CompatButton>
        </div>
      </div>

      <!-- Right: AI Panel -->
      <aside class="onboarding-ai">
        <AIChatPanel :factory-id="factoryId" :selected-module="''" @apply-diff="() => {}" />
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useCanvasEditor } from './composables/useCanvasEditor'
import { applyTemplate, submitForReview, publishNow } from '@/api/canvasApi'
import { saveModuleConfig } from '@/api/configApi'
import { CompatButton, CompatStep, CompatSteps } from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import type { OnboardingState } from '@/types/canvas'
import AIChatPanel from './components/AIChatPanel.vue'
import OnboardingStep1Template from './components/OnboardingStep1Template.vue'
import OnboardingStep2Modules from './components/OnboardingStep2Modules.vue'
import OnboardingStep3Workflows from './components/OnboardingStep3Workflows.vue'
import OnboardingStep4Review from './components/OnboardingStep4Review.vue'

const { notify, confirmBox } = usePlatformAFeedback()
const emit = defineEmits<{ complete: [] }>()
const { factoryId, isOnboarding } = useCanvasEditor()

const step = ref(1)
const state = ref<OnboardingState>({
  step: 1,
  selectedTemplate: null,
  enabledModules: [],
  workflowsConfirmed: false,
})

const canNext = computed(() => {
  if (step.value === 1) return !!state.value.selectedTemplate
  if (step.value === 2) return state.value.enabledModules.length > 0
  if (step.value === 3) return true // overview confirmation
  return true
})

async function nextStep() {
  if (step.value === 1 && state.value.selectedTemplate) {
    // Apply template
    try {
      await applyTemplate(factoryId.value, state.value.selectedTemplate)
      notify.success(`模板 ${state.value.selectedTemplate} 已应用`)
    } catch (e) { /* axios interceptor already displayed error toast */ }
  }
  step.value++
}

async function finish() {
  // Round 4 Fix P1-19: real API calls instead of just closing wizard.
  // Flow: for each selected enabled module → saveModuleConfig to persist enabled state →
  //       (optional) submit for review → immediate publish → mark onboarding complete.
  try {
    const confirm = await confirmBox(
      '完成向导将创建配置草稿并立即发布。是否继续？',
      '确认发布',
      { type: 'warning', confirmButtonText: '发布', cancelButtonText: '取消' }
    ).catch(() => false)
    if (!confirm) return

    // Persist enabled modules as a draft
    for (const moduleCode of state.value.enabledModules) {
      try {
        await saveModuleConfig(factoryId.value, moduleCode, { enabled: true })
      } catch (e) {
        console.warn(`Failed to persist ${moduleCode}:`, e)
      }
    }

    // Try to publish — gracefully degrades if user lacks permission
    try {
      await publishNow(factoryId.value)
      notify.success('配置已发布')
    } catch (e: any) {
      // Not all roles can publish-now; leave as DRAFT for super_admin to approve later
      console.warn('Auto-publish failed, leaving as DRAFT:', e?.message)
      notify.info('配置已保存为草稿，请联系管理员审核发布')
    }

    isOnboarding.value = false
    emit('complete')
  } catch (e: any) {
    notify.error('完成向导失败: ' + (e?.message || 'unknown'))
  }
}
</script>

<style scoped>
.onboarding { height: calc(100vh - 60px); display: flex; flex-direction: column; }
.onboarding-body { display: flex; flex: 1; overflow: hidden; }
.onboarding-main { flex: 1; padding: 24px; overflow-y: auto; }
.onboarding-ai { width: 300px; border-left: 1px solid var(--el-border-color); flex-shrink: 0; overflow-y: auto; }
.onboarding-nav { display: flex; gap: 8px; justify-content: center; margin-top: 24px; }
</style>
