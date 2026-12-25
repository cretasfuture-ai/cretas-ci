<!--
  EncodingRulesPanel — Phase B Factory Config Hub sub-tab 5.

  业务单据编号规则 CRUD.
  Pattern placeholders: {PREFIX}, {FACTORY}, {YYYY}, {MM}, {DD}, {SEQ:N}
  Example: MB-{FACTORY}-{YYYYMMDD}-{SEQ:4} → MB-F001-20260522-0001
-->
<template>
  <div class="encoding-rules-panel">
    <div class="toolbar">
      <CompatButton type="primary" @click="openCreate">新增规则</CompatButton>
      <CompatButton @click="loadData">刷新</CompatButton>
    </div>

    <CompatTable :loading="loading" :data="rows" stripe>
      <CompatTableColumn prop="entityType" label="实体类型" width="160" />
      <CompatTableColumn prop="ruleName" label="规则名称" width="140" />
      <CompatTableColumn prop="encodingPattern" label="编码模板" min-width="240" show-overflow-tooltip />
      <CompatTableColumn prop="prefix" label="前缀" width="80" />
      <CompatTableColumn prop="sequenceLength" label="序号长度" width="100" />
      <CompatTableColumn prop="resetCycle" label="重置周期" width="100">
        <template #default="{ row }">
          {{ RESET_CYCLE_LABELS[row.resetCycle as ResetCycle] || row.resetCycle }}
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="currentSequence" label="当前序号" width="100" />
      <CompatTableColumn prop="version" label="业务版本" width="90">
        <template #default="{ row }">v{{ row.version }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="操作" width="120" fixed="right">
        <template #default="{ row }">
          <CompatButton size="small" @click="openEdit(row)">编辑</CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <CompatDialog v-model="dialogOpen" :title="dialogTitle" width="600px">
      <CompatForm :model="form" label-width="140px">
        <CompatFormItem label="实体类型" required>
          <CompatInput v-model="form.entityType" :disabled="editingId != null"
                    placeholder="例: MATERIAL_BATCH / PROCESSING_BATCH / SHIPMENT" />
        </CompatFormItem>
        <CompatFormItem label="规则名称" required>
          <CompatInput v-model="form.ruleName" placeholder="例: 原材料批次编号" />
        </CompatFormItem>
        <CompatFormItem label="规则描述">
          <CompatInput v-model="form.ruleDescription" type="textarea" :rows="2" />
        </CompatFormItem>
        <CompatFormItem label="编码模板" required>
          <CompatInput v-model="form.encodingPattern" placeholder="MB-{FACTORY}-{YYYYMMDD}-{SEQ:4}" />
        </CompatFormItem>
        <CompatFormItem>
          <CompatText type="info" size="small">
            占位符: {{ '{PREFIX} {FACTORY} {YYYY} {MM} {DD} {SEQ:N}' }}
          </CompatText>
        </CompatFormItem>
        <CompatFormItem label="前缀">
          <CompatInput v-model="form.prefix" placeholder="MB / SH / QI / ..." />
        </CompatFormItem>
        <CompatFormItem label="序号长度">
          <CompatInputNumber v-model="form.sequenceLength" :min="1" :max="10" />
        </CompatFormItem>
        <CompatFormItem label="重置周期" required>
          <CompatSelect v-model="form.resetCycle">
            <CompatOption
              v-for="r in RESET_CYCLE_OPTIONS"
              :key="r.value"
              :label="r.label"
              :value="r.value"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="分隔符">
          <CompatInput v-model="form.separator" placeholder="-" maxlength="5" />
        </CompatFormItem>
        <CompatFormItem label="包含工厂代码">
          <CompatSwitch v-model="form.includeFactoryCode" />
        </CompatFormItem>
        <CompatFormItem label="启用">
          <CompatSwitch v-model="form.enabled" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogOpen = false">取消</CompatButton>
        <CompatButton type="primary" :loading="saving" @click="onSave">保存</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import {
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatSelect,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatText,
} from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import {
  listEncodingRules,
  createEncodingRule,
  updateEncodingRule,
  RESET_CYCLE_LABELS,
  type EncodingRule,
  type ResetCycle,
} from '@/api/factoryConfigHub'

const { notify } = usePlatformAFeedback()

interface Props {
  factoryId: string
}
const props = defineProps<Props>()

const RESET_CYCLE_OPTIONS = [
  { value: 'DAILY', label: '每日重置' },
  { value: 'MONTHLY', label: '每月重置' },
  { value: 'YEARLY', label: '每年重置' },
  { value: 'NEVER', label: '不重置' },
]

const loading = ref(false)
const saving = ref(false)
const rows = ref<EncodingRule[]>([])
const dialogOpen = ref(false)
const editingId = ref<string | null>(null)
const editingLockVersion = ref<number>(0)
const dialogTitle = computed(() => editingId.value == null ? '新增编码规则' : '编辑编码规则')

const form = reactive<Partial<EncodingRule>>({
  enabled: true,
  includeFactoryCode: true,
  separator: '-',
  resetCycle: 'DAILY',
  sequenceLength: 4,
})

async function loadData() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await listEncodingRules(props.factoryId)
    if (res.success && res.data) rows.value = res.data
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editingId.value = null
  editingLockVersion.value = 0
  Object.assign(form, {
    entityType: '',
    ruleName: '',
    ruleDescription: '',
    encodingPattern: '',
    prefix: '',
    sequenceLength: 4,
    resetCycle: 'DAILY' as ResetCycle,
    separator: '-',
    includeFactoryCode: true,
    enabled: true,
  })
  dialogOpen.value = true
}

function openEdit(row: EncodingRule) {
  editingId.value = row.id ?? null
  editingLockVersion.value = row.lockVersion
  Object.assign(form, {
    entityType: row.entityType,
    ruleName: row.ruleName,
    ruleDescription: row.ruleDescription,
    encodingPattern: row.encodingPattern,
    prefix: row.prefix,
    sequenceLength: row.sequenceLength,
    resetCycle: row.resetCycle,
    separator: row.separator,
    includeFactoryCode: row.includeFactoryCode,
    enabled: row.enabled,
  })
  dialogOpen.value = true
}

async function onSave() {
  if (!form.entityType || !form.ruleName || !form.encodingPattern) {
    notify.warning('实体类型 / 规则名 / 编码模板 均必填')
    return
  }
  saving.value = true
  try {
    if (editingId.value == null) {
      await createEncodingRule(props.factoryId, form)
      notify.success('规则已创建')
    } else {
      await updateEncodingRule(props.factoryId, editingId.value, {
        ...form,
        lockVersion: editingLockVersion.value,
      })
      notify.success('规则已更新, 业务版本递增')
    }
    dialogOpen.value = false
    await loadData()
  } catch (e: any) {
    const errorCode = e?.response?.data?.errorCode
    if (errorCode === 'VERSION_CONFLICT') {
      notify.warning('规则被他人修改, 刷新后重试')
      await loadData()
      dialogOpen.value = false
    }
  } finally {
    saving.value = false
  }
}

onMounted(loadData)
</script>

<style scoped>
.encoding-rules-panel {
  padding: 8px 0;
}
.toolbar {
  margin-bottom: 12px;
  display: flex;
  gap: 8px;
}
</style>
