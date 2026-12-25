<!-- ValidationRulePanel.vue — Tab 5: rule toggle + severity + condition -->
<template>
  <div class="validation-rule-panel">
    <CompatTable :data="rules" border size="small">
      <CompatTableColumn label="启用" width="60" align="center">
        <template #default="{ row }">
          <CompatSwitch v-model="row.enabled" @change="saveRule(row)" />
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="ruleCode" label="规则代码" width="160" />
      <CompatTableColumn prop="operation" label="操作" width="100" />
      <CompatTableColumn label="严重级别" width="100">
        <template #default="{ row }">
          <CompatSelect v-model="row.severity" size="small" @change="saveRule(row)">
            <CompatOption label="阻止" value="BLOCK" />
            <CompatOption label="警告" value="WARN" />
            <CompatOption label="提示" value="INFO" />
          </CompatSelect>
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="condition" label="条件 (SpEL)" min-width="200">
        <template #default="{ row }">
          <CompatInput v-model="row.condition" size="small" @change="saveRule(row)" />
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="errorMessage" label="错误消息" min-width="200">
        <template #default="{ row }">
          <CompatInput v-model="row.errorMessage" size="small" @change="saveRule(row)" />
        </template>
      </CompatTableColumn>
    </CompatTable>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { getValidationRules, setValidationRule } from '@/api/canvasApi'
import { CompatInput, CompatOption, CompatSelect, CompatSwitch, CompatTable, CompatTableColumn } from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import type { ValidationRule } from '@/types/canvas'

const { notify } = usePlatformAFeedback()

const props = defineProps<{
  factoryId: string
  moduleCode?: string
}>()

const rules = ref<ValidationRule[]>([])

async function load() {
  if (!props.factoryId) return
  const res = await getValidationRules(props.factoryId, props.moduleCode)
  rules.value = res.data || []
}

async function saveRule(rule: ValidationRule) {
  try {
    await setValidationRule(props.factoryId, rule.ruleCode, rule)
    notify.success(`规则 ${rule.ruleCode} 已保存`)
  } catch (e) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', e);
  }
}

watch(() => props.moduleCode, load)
onMounted(load)
</script>

<style scoped>
.validation-rule-panel { padding: 12px; }
</style>
