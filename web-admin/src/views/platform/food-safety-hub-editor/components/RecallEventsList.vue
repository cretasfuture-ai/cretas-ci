<!--
  RecallEventsList — Sub-tab 4 / 8.

  食品召回事件主表 — 食品安全法第 63 条 强制召回闭环.
  status 流转: INVESTIGATING → NOTIFYING → FROZEN → REPORTED → COMPLETED.

  fool-proof Rule 2: dialog 含 eventCode + 涉事产品类别.
  fool-proof Rule 3: status / triggerReason 用 dropdown (枚举 + 标准选项).
  fool-proof Rule 5: 列表行有 "查看行动" 按钮跳转 timeline.
  AUD-4: PUT 携带 version.
-->
<template>
  <div class="recall-events-list">
    <div class="toolbar">
      <CompatButton type="primary" @click="openCreate">新建召回事件</CompatButton>
      <CompatSelect
        v-model="statusFilter"
        placeholder="按状态过滤"
        clearable
        style="width: 200px; margin-left: 16px;"
      >
        <CompatOption label="全部" value="" />
        <CompatOption
          v-for="(label, key) in RecallStatusLabels"
          :key="key"
          :label="label"
          :value="key"
        />
      </CompatSelect>
      <CompatText type="info" size="small" style="margin-left: 12px;">
        共 {{ filteredRows.length }} 起
      </CompatText>
    </div>

    <CompatTable
      :loading="loading"
      :data="filteredRows"
      class="table"
      empty-text="暂无召回事件"
      stripe
    >
      <CompatTableColumn prop="eventCode" label="召回编号" width="180" />
      <CompatTableColumn prop="affectedProductCategory" label="涉事产品" width="140" show-overflow-tooltip />
      <CompatTableColumn label="触发时间" width="170">
        <template #default="{ row }">
          {{ formatDate(row.triggerTime) }}
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="状态" width="140">
        <template #default="{ row }">
          <CompatTag :type="recallTagType(row.status)" size="small">
            {{ recallStatusLabel(row.status) }}
          </CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="预估损失" width="140">
        <template #default="{ row }">
          <span v-if="row.estimatedLoss != null">¥ {{ row.estimatedLoss }}</span>
          <span v-else class="muted">未填</span>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="操作" width="220" fixed="right">
        <template #default="{ row }">
          <CompatButton type="primary" link size="small" @click="openEdit(row)">
            编辑
          </CompatButton>
          <CompatButton type="primary" link size="small" @click="openActions(row)">
            查看行动
          </CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <!-- Create / Edit dialog -->
    <CompatDialog
      v-model="dialogOpen"
      :title="dialogTitle"
      width="640px"
      destroy-on-close
    >
      <CompatForm
        ref="formRef"
        :model="form"
        label-width="120px"
        :rules="formRules"
      >
        <CompatFormItem label="召回编号" prop="eventCode">
          <CompatInput
            v-model="form.eventCode"
            placeholder="e.g. RECALL-20260801-001"
            :disabled="dialogMode === 'edit'"
          />
        </CompatFormItem>
        <CompatFormItem label="涉事产品" prop="affectedProductCategory">
          <CompatInput v-model="form.affectedProductCategory" placeholder="e.g. 卤猪蹄" />
        </CompatFormItem>
        <CompatFormItem label="触发原因" prop="triggerReason">
          <!-- fool-proof Rule 3: 常见原因 dropdown + 自定义 -->
          <CompatSelect
            v-model="triggerReasonPreset"
            placeholder="选择原因或填写"
            clearable
            style="width: 100%; margin-bottom: 8px;"
            @change="onTriggerReasonPreset"
          >
            <CompatOption label="客户投诉" value="客户投诉" />
            <CompatOption label="内部巡检发现" value="内部巡检发现" />
            <CompatOption label="监管部门通知" value="监管部门通知" />
            <CompatOption label="供应商主动报告" value="供应商主动报告" />
            <CompatOption label="HACCP 偏离触发" value="HACCP 偏离触发" />
            <CompatOption label="其他" value="OTHER" />
          </CompatSelect>
          <CompatInput
            v-model="form.triggerReason"
            type="textarea"
            :rows="3"
            placeholder="详细描述触发原因 / 已知影响"
          />
        </CompatFormItem>
        <CompatFormItem label="状态" prop="status" v-if="dialogMode === 'edit'">
          <CompatSelect v-model="form.status" style="width: 100%">
            <CompatOption
              v-for="(label, key) in RecallStatusLabels"
              :key="key"
              :label="label"
              :value="key"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="触发用户 ID" prop="triggeredByUserId" v-if="dialogMode === 'create'">
          <CompatInputNumber v-model="form.triggeredByUserId" :min="1" />
        </CompatFormItem>
        <CompatFormItem label="预估损失 (元)">
          <CompatInputNumber
            :model-value="form.estimatedLoss == null ? undefined : Number(form.estimatedLoss)"
            :precision="2"
            :min="0"
            @update:model-value="form.estimatedLoss = $event ?? null"
          />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogOpen = false">取消</CompatButton>
        <CompatButton type="primary" :loading="saving" @click="onSave">
          保存
        </CompatButton>
      </template>
    </CompatDialog>

    <!-- Actions timeline dialog -->
    <CompatDialog
      v-model="actionsOpen"
      :title="`召回行动 — ${actionsRow?.eventCode || ''}`"
      width="560px"
    >
      <CompatTimeline v-if="actions.length > 0">
        <CompatTimelineItem
          v-for="a in actions"
          :key="a.id"
          :timestamp="formatDate(a.createdAt)"
        >
          行动 #{{ a.id }} (事件 #{{ a.recallEventId }})
        </CompatTimelineItem>
      </CompatTimeline>
      <CompatEmpty v-else description="此召回事件暂无行动记录" />
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import {
  CompatButton,
  CompatDialog,
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  CompatText,
  CompatTimeline,
  CompatTimelineItem,
  type CompatFormInstance,
} from '@/components/compat'
import {
  listRecalls,
  createRecall,
  updateRecall,
  listRecallActions,
  type RecallEvent,
  type RecallAction,
  type RecallStatus,
  RecallStatusLabels,
  RecallStatusTagType,
} from '@/api/foodSafetyHub'

interface Props {
  factoryId: string
}
const props = defineProps<Props>()

const loading = ref(false)
const saving = ref(false)
const rows = ref<RecallEvent[]>([])
const statusFilter = ref<RecallStatus | ''>('')

const dialogOpen = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const editingId = ref<number | null>(null)
const editingVersion = ref<number | undefined>(undefined)
const triggerReasonPreset = ref('')

const actionsOpen = ref(false)
const actionsRow = ref<RecallEvent | null>(null)
const actions = ref<RecallAction[]>([])

const blankForm = (): RecallEvent => ({
  eventCode: '',
  triggerReason: '',
  affectedProductCategory: '',
  triggeredByUserId: 1,
  status: 'INVESTIGATING',
  estimatedLoss: null,
})
const form = ref<RecallEvent>(blankForm())
const formRef = ref<CompatFormInstance>()
const formRules = {
  eventCode: [{ required: true, message: '请填写召回编号', trigger: 'blur' }],
  affectedProductCategory: [{ required: true, message: '请填写涉事产品类别', trigger: 'blur' }],
  triggerReason: [{ required: true, message: '请填写触发原因', trigger: 'blur' }],
  triggeredByUserId: [{ required: true, message: '请填写触发用户 ID', trigger: 'blur' }],
}

const dialogTitle = computed(() => {
  if (dialogMode.value === 'create') return '新建召回事件'
  // fool-proof Rule 2: 编辑 dialog 标题含 entity 身份
  return `编辑召回 — ${form.value.eventCode || ''} (${form.value.affectedProductCategory || ''})`
})

const filteredRows = computed(() => {
  if (!statusFilter.value) return rows.value
  return rows.value.filter((r) => r.status === statusFilter.value)
})

function recallStatusLabel(s?: string) {
  return s ? RecallStatusLabels[s as RecallStatus] || s : ''
}
function recallTagType(s?: string) {
  return s ? RecallStatusTagType[s as RecallStatus] || 'info' : 'info'
}
function formatDate(s?: string) {
  if (!s) return ''
  return s.replace('T', ' ').substring(0, 19)
}

function onTriggerReasonPreset(v: string) {
  if (v === 'OTHER' || !v) return
  // Prefill textarea (user can extend)
  if (!form.value.triggerReason) form.value.triggerReason = v
}

async function reload() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await listRecalls(props.factoryId)
    rows.value = res.success && res.data ? res.data : []
  } finally {
    loading.value = false
  }
}

function openCreate() {
  dialogMode.value = 'create'
  editingId.value = null
  editingVersion.value = undefined
  triggerReasonPreset.value = ''
  form.value = blankForm()
  dialogOpen.value = true
}

function openEdit(row: RecallEvent) {
  dialogMode.value = 'edit'
  editingId.value = row.id ?? null
  editingVersion.value = row.version
  triggerReasonPreset.value = ''
  form.value = { ...row }
  dialogOpen.value = true
}

async function openActions(row: RecallEvent) {
  if (row.id == null) return
  actionsRow.value = row
  const res = await listRecallActions(props.factoryId, row.id)
  actions.value = res.success && res.data ? res.data : []
  actionsOpen.value = true
}

async function onSave() {
  await formRef.value?.validate()
  saving.value = true
  try {
    if (dialogMode.value === 'create') {
      const res = await createRecall(props.factoryId, form.value)
      if (res.success) {
        dialogOpen.value = false
        await reload()
      }
    } else if (editingId.value != null) {
      const payload = { ...form.value, version: editingVersion.value }
      const res = await updateRecall(props.factoryId, editingId.value, payload)
      if (res.success) {
        dialogOpen.value = false
        await reload()
      }
    }
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void reload()
})
</script>

<style scoped>
.recall-events-list {
  padding: 0;
}
.toolbar {
  margin-bottom: 12px;
  display: flex;
  align-items: center;
}
.table {
  margin-top: 8px;
}
.muted {
  color: var(--cs-muted);
}
</style>
