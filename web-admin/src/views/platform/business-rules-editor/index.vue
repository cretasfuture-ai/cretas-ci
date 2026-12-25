<!--
  business-rules-editor/index.vue
  Canvas-Rules Phase 4a — Tab container hosting:
    - RulesList: CRUD + toggle of business rules (grouped by scope)
    - ExecutionLogsList: paged history of rule executions

  Spec: docs/superpowers/specs/2026-05-18-canvas-rules-phase4a-spec.md §4
  Mounted from canvas-editor as activeTab='business-rules'.
-->
<template>
  <div class="business-rules-editor">
    <CompatTabs
      :model-value="activeSubTab"
      type="border-card"
      class="brules-tabs"
      @update:model-value="(v) => (activeSubTab = v as 'rules' | 'execution-logs')"
    >
      <CompatTabPane label="规则列表" name="rules">
        <RulesList :factory-id="factoryId" @select-logs="onSelectLogs" />
      </CompatTabPane>
      <CompatTabPane label="执行日志" name="execution-logs">
        <ExecutionLogsList :factory-id="factoryId" :default-rule-id="selectedLogRuleId" />
      </CompatTabPane>
    </CompatTabs>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { CompatTabPane, CompatTabs } from '@/components/compat'
import RulesList from './components/RulesList.vue'
import ExecutionLogsList from './components/ExecutionLogsList.vue'

defineProps<{
  factoryId: string
}>()

const activeSubTab = ref<'rules' | 'execution-logs'>('rules')
const selectedLogRuleId = ref<string>('')

function onSelectLogs(ruleId: string) {
  selectedLogRuleId.value = ruleId
  activeSubTab.value = 'execution-logs'
}
</script>

<style scoped>
.business-rules-editor {
  height: 100%;
  padding: 12px;
  box-sizing: border-box;
  overflow: auto;
}
.brules-tabs {
  height: 100%;
}
</style>
