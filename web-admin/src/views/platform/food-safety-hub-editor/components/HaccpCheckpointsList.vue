<!--
  HaccpCheckpointsList — Sub-tab 1 / 8.

  HACCP 关键控制点 (Critical Control Point) 完整 CRUD.
  fool-proof Rule 2: dialog header 显示 checkpointCode + name.
  fool-proof Rule 3: hazardType 用 dropdown.
  fool-proof Rule 4: 重复 code 创建 → 409 + 跳编辑.
  AUD-4: PUT 携带 version 字段, 后端做乐观锁检查.
-->
<template>
  <div class="haccp-checkpoints-list">
    <div class="toolbar">
      <CompatButton type="primary" @click="openCreate">新建 CCP</CompatButton>
      <CompatCheckbox v-model="activeOnly" @change="reload" style="margin-left: 16px;">
        仅显示启用
      </CompatCheckbox>
      <CompatInput
        v-model="search"
        placeholder="搜索编码 / 名称"
        clearable
        style="width: 240px; margin-left: 12px;"
      />
    </div>

    <CompatTable
      :loading="loading"
      :data="filteredRows"
      class="table"
      empty-text="暂无 HACCP 关键控制点 (CCP) 配置"
      stripe
    >
      <CompatTableColumn prop="checkpointCode" label="编码" width="120" />
      <CompatTableColumn prop="name" label="名称" min-width="160" show-overflow-tooltip />
      <CompatTableColumn label="危害类型" width="140">
        <template #default="{ row }">
          <CompatTag :type="hazardTagType(row.hazardType)" size="small">
            {{ hazardLabel(row.hazardType) }}
          </CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="临界限值" width="180">
        <template #default="{ row }">
          {{ row.criticalLimitMin }} ~ {{ row.criticalLimitMax }} {{ row.unit }}
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="所属工序" min-width="140">
        <template #default="{ row }">
          <span v-if="row.workProcessId">{{ workProcessName(row.workProcessId) }}</span>
          <span v-else class="muted">未挂工序（报工时不录）</span>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="启用" width="80">
        <template #default="{ row }">
          <CompatTag v-if="row.active" type="success" size="small">启用</CompatTag>
          <CompatTag v-else type="info" size="small">已停用</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="updatedAt" label="更新时间" width="170">
        <template #default="{ row }">
          {{ formatDate(row.updatedAt) }}
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="操作" width="160" fixed="right">
        <template #default="{ row }">
          <CompatButton type="primary" link size="small" @click="openEdit(row)">
            编辑
          </CompatButton>
          <CompatButton type="danger" link size="small" @click="confirmDelete(row)">
            停用
          </CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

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
        <CompatFormItem label="CCP 编码" prop="checkpointCode">
          <CompatInput
            v-model="form.checkpointCode"
            placeholder="e.g. CCP-01"
            :disabled="dialogMode === 'edit'"
          />
        </CompatFormItem>
        <CompatFormItem label="CCP 名称" prop="name">
          <CompatInput v-model="form.name" placeholder="e.g. 中心温度 / 冷却时间" />
        </CompatFormItem>
        <CompatFormItem label="危害类型" prop="hazardType">
          <CompatSelect v-model="form.hazardType" style="width: 100%">
            <CompatOption
              v-for="t in HAZARD_TYPES"
              :key="t.value"
              :label="t.label"
              :value="t.value"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="临界限值下限" prop="criticalLimitMin">
          <CompatInputNumber
            :model-value="form.criticalLimitMin == null ? undefined : Number(form.criticalLimitMin)"
            :precision="4"
            @update:model-value="form.criticalLimitMin = $event ?? null"
          />
        </CompatFormItem>
        <CompatFormItem label="临界限值上限" prop="criticalLimitMax">
          <CompatInputNumber
            :model-value="form.criticalLimitMax == null ? undefined : Number(form.criticalLimitMax)"
            :precision="4"
            @update:model-value="form.criticalLimitMax = $event ?? null"
          />
        </CompatFormItem>
        <CompatFormItem label="单位" prop="unit">
          <CompatInput v-model="form.unit" placeholder="e.g. ℃ / min / mg/kg" />
        </CompatFormItem>
        <CompatFormItem label="所属工序">
          <CompatSelect
            v-model="form.workProcessId"
            clearable
            filterable
            placeholder="选择工序（该工序报工时必须录入本 CCP）"
            style="width: 100%"
            data-testid="ccp-work-process"
          >
            <CompatOption v-for="wp in workProcesses" :key="wp.id" :label="wp.processName" :value="wp.id" />
          </CompatSelect>
          <div class="form-tip">
            挂上后：Workflow 里用到这个工序的每一道，报工时都要先录实测值；超出临界限值会自动记偏离，该批次转为待检。
          </div>
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="form.description" type="textarea" :rows="2" />
        </CompatFormItem>
        <CompatFormItem label="监控程序">
          <CompatInput
            v-model="form.monitoringProcedure"
            type="textarea"
            :rows="2"
            placeholder="e.g. 每批次产品出锅前用红外测温计测量中心位置"
          />
        </CompatFormItem>
        <CompatFormItem label="纠偏措施">
          <CompatInput
            v-model="form.correctiveAction"
            type="textarea"
            :rows="2"
            placeholder="e.g. 中心温度不达标 → 继续加热 5 min 重测"
          />
        </CompatFormItem>
        <CompatFormItem label="启用">
          <CompatSwitch v-model="form.active" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogOpen = false">取消</CompatButton>
        <CompatButton type="primary" :loading="saving" @click="onSave">
          保存
        </CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import {
  CompatButton,
  CompatCheckbox,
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
  CompatTag,
  type CompatFormInstance,
} from '@/components/compat'
import { usePlatformBFeedback } from '@/views/platform/platformBFeedback'
import {
  listCheckpoints,
  createCheckpoint,
  updateCheckpoint,
  deleteCheckpoint,
  type HaccpCheckpoint,
  type HazardType,
  HazardTypeLabels,
} from '@/api/foodSafetyHub'
import { getActiveWorkProcesses, type WorkProcessItem } from '@/api/processProduction'

interface Props {
  factoryId: string
}
const props = defineProps<Props>()
const { confirmBox } = usePlatformBFeedback()

const loading = ref(false)
const saving = ref(false)
// 缺口 13: CCP 挂工序的下拉
const workProcesses = ref<WorkProcessItem[]>([])
async function loadWorkProcesses() {
  if (!props.factoryId) return
  try {
    const res = await getActiveWorkProcesses(props.factoryId)
    workProcesses.value = res.success && Array.isArray(res.data) ? res.data : []
  } catch {
    workProcesses.value = []
  }
}
function workProcessName(id: string) {
  return workProcesses.value.find((w) => w.id === id)?.processName ?? id
}
const rows = ref<HaccpCheckpoint[]>([])
const search = ref('')
const activeOnly = ref(false)

const dialogOpen = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const editingId = ref<number | null>(null)
const editingVersion = ref<number | undefined>(undefined)

const HAZARD_TYPES = [
  { value: 'BIOLOGICAL', label: '生物性危害' },
  { value: 'CHEMICAL', label: '化学性危害' },
  { value: 'PHYSICAL', label: '物理性危害' },
] as const

const blankForm = (): HaccpCheckpoint => ({
  checkpointCode: '',
  name: '',
  hazardType: 'BIOLOGICAL',
  description: '',
  criticalLimitMin: 0,
  criticalLimitMax: 0,
  unit: '',
  monitoringProcedure: '',
  correctiveAction: '',
  verificationProcedure: '',
  recordKeeping: '',
  workProcessId: null,
  active: true,
})
const form = ref<HaccpCheckpoint>(blankForm())
const formRef = ref<CompatFormInstance>()
const formRules = {
  checkpointCode: [{ required: true, message: '请填写 CCP 编码', trigger: 'blur' }],
  name: [{ required: true, message: '请填写 CCP 名称', trigger: 'blur' }],
  hazardType: [{ required: true, message: '请选择危害类型', trigger: 'change' }],
  unit: [{ required: true, message: '请填写单位', trigger: 'blur' }],
}

const dialogTitle = computed(() => {
  if (dialogMode.value === 'create') return '新建 HACCP 关键控制点 (CCP)'
  // fool-proof Rule 2: dialog header 含 entity 身份信息
  return `编辑 — ${form.value.checkpointCode || ''} ${form.value.name || ''}`
})

const filteredRows = computed(() => {
  if (!search.value.trim()) return rows.value
  const kw = search.value.toLowerCase()
  return rows.value.filter(
    (r) =>
      (r.checkpointCode || '').toLowerCase().includes(kw) ||
      (r.name || '').toLowerCase().includes(kw),
  )
})

function hazardLabel(t?: string) {
  return t ? HazardTypeLabels[t as HazardType] || t : ''
}
function hazardTagType(t?: string) {
  if (t === 'BIOLOGICAL') return 'danger'
  if (t === 'CHEMICAL') return 'warning'
  return 'info'
}
function formatDate(s?: string) {
  if (!s) return ''
  return s.replace('T', ' ').substring(0, 19)
}

async function reload() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await listCheckpoints(props.factoryId, activeOnly.value || undefined)
    rows.value = res.success && res.data ? res.data : []
  } finally {
    loading.value = false
  }
}

function openCreate() {
  dialogMode.value = 'create'
  editingId.value = null
  editingVersion.value = undefined
  form.value = blankForm()
  dialogOpen.value = true
}

function openEdit(row: HaccpCheckpoint) {
  dialogMode.value = 'edit'
  editingId.value = row.id ?? null
  editingVersion.value = row.version
  form.value = { ...row }
  dialogOpen.value = true
}

async function onSave() {
  await formRef.value?.validate()
  saving.value = true
  try {
    if (dialogMode.value === 'create') {
      const res = await createCheckpoint(props.factoryId, form.value)
      if (res.success) {
        dialogOpen.value = false
        await reload()
      }
    } else if (editingId.value != null) {
      // AUD-4: include version field for optimistic lock
      const payload = { ...form.value, version: editingVersion.value }
      const res = await updateCheckpoint(props.factoryId, editingId.value, payload)
      if (res.success) {
        dialogOpen.value = false
        await reload()
      }
    }
  } finally {
    saving.value = false
  }
}

async function confirmDelete(row: HaccpCheckpoint) {
  // fool-proof Rule 2: confirm dialog 显示 entity 身份
  await confirmBox(
    `确定停用 ${row.checkpointCode} ${row.name}? 历史监控记录会保留, 但新批次将无法使用此 CCP.`,
    '停用确认',
    { confirmButtonText: '确定停用', cancelButtonText: '取消', type: 'warning' },
  )
  if (row.id == null) return
  await deleteCheckpoint(props.factoryId, row.id)
  await reload()
}

onMounted(() => {
  void reload()
  void loadWorkProcesses()
})
</script>

<style scoped>
.haccp-checkpoints-list {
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
  font-size: 12px;
}
.form-tip {
  font-size: 12px;
  color: var(--cs-muted);
  line-height: 1.5;
}
</style>
