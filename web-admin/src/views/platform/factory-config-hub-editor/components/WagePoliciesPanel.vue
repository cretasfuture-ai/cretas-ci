<!--
  WagePoliciesPanel — Phase B Factory Config Hub sub-tab 4.

  工资模式 (PIECE_RATE 计件 / HOURLY 计时 / MIXED 混合) — factory default + per-employee override.
-->
<template>
  <div class="wage-policies-panel">
    <div class="toolbar">
      <CompatButton type="primary" @click="openCreate">新增策略</CompatButton>
      <CompatButton @click="loadData">刷新</CompatButton>
    </div>

    <CompatTable :loading="loading" :data="rows" stripe>
      <CompatTableColumn label="范围" width="180">
        <template #default="{ row }">
          <CompatTag v-if="row.employeeId == null" type="warning">工厂默认</CompatTag>
          <CompatTag v-else type="success">员工 #{{ row.employeeId }}</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="模式" width="120">
        <template #default="{ row }">
          <CompatTag :type="modeTagType(row.mode)">{{ MODE_LABELS[row.mode as WageMode] }}</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="mixedFormulaHint" label="MIXED 公式提示" min-width="180" show-overflow-tooltip />
      <CompatTableColumn label="启用" width="80">
        <template #default="{ row }">
          <CompatTag v-if="row.isActive" type="success">启用</CompatTag>
          <CompatTag v-else type="info">停用</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="notes" label="备注" min-width="180" show-overflow-tooltip />
      <CompatTableColumn label="操作" width="180" fixed="right">
        <template #default="{ row }">
          <CompatButton size="small" @click="openEdit(row)">编辑</CompatButton>
          <CompatButton
            size="small"
            :type="row.isActive ? 'danger' : 'success'"
            @click="toggleActive(row)"
          >
            {{ row.isActive ? '停用' : '启用' }}
          </CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <CompatDialog v-model="dialogOpen" :title="dialogTitle" width="520px">
      <CompatForm :model="form" label-width="140px">
        <CompatFormItem label="员工 ID">
          <CompatInputNumber v-model="form.employeeId" :min="0" />
          <CompatText type="info" size="small" style="margin-left: 8px">(留空 = 工厂默认)</CompatText>
        </CompatFormItem>
        <CompatFormItem label="工资模式" required>
          <CompatSelect v-model="form.mode" placeholder="选择计酬方式">
            <CompatOption
              v-for="m in MODE_OPTIONS"
              :key="m.value"
              :label="m.label"
              :value="m.value"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem v-if="form.mode === 'MIXED'" label="混合公式提示">
          <CompatInput
            v-model="form.mixedFormulaHint"
            placeholder="例: 基础工时 + 80% 计件提成 (UI 提示, 计算用 HOURLY + PIECE_RATE 全额相加)"
          />
        </CompatFormItem>
        <CompatFormItem label="启用">
          <CompatSwitch v-model="form.isActive" />
        </CompatFormItem>
        <CompatFormItem label="备注">
          <CompatInput v-model="form.notes" type="textarea" :rows="3" />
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
  CompatTag,
  CompatText,
} from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import {
  listWagePolicies,
  createWagePolicy,
  updateWagePolicy,
  WAGE_MODE_LABELS,
  type WagePolicy,
  type WageMode,
} from '@/api/factoryConfigHub'

const { notify } = usePlatformAFeedback()

interface Props {
  factoryId: string
}
const props = defineProps<Props>()

const MODE_LABELS = WAGE_MODE_LABELS
const MODE_OPTIONS = [
  { value: 'PIECE_RATE', label: '计件 (PIECE_RATE)' },
  { value: 'HOURLY', label: '计时 (HOURLY)' },
  { value: 'MIXED', label: '混合 (MIXED)' },
]

function modeTagType(mode: WageMode): 'success' | 'warning' | 'info' {
  if (mode === 'HOURLY') return 'success'
  if (mode === 'MIXED') return 'warning'
  return 'info'
}

const loading = ref(false)
const saving = ref(false)
const rows = ref<WagePolicy[]>([])
const dialogOpen = ref(false)
const editingId = ref<number | null>(null)
const dialogTitle = computed(() => editingId.value == null ? '新增工资策略' : '编辑工资策略')

const form = reactive<Partial<WagePolicy>>({
  mode: 'PIECE_RATE',
  isActive: true,
})

async function loadData() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await listWagePolicies(props.factoryId)
    if (res.success && res.data) rows.value = res.data
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editingId.value = null
  form.employeeId = undefined
  form.mode = 'PIECE_RATE'
  form.mixedFormulaHint = ''
  form.isActive = true
  form.notes = ''
  dialogOpen.value = true
}

function openEdit(row: WagePolicy) {
  editingId.value = row.id ?? null
  form.employeeId = row.employeeId ?? undefined
  form.mode = row.mode
  form.mixedFormulaHint = row.mixedFormulaHint
  form.isActive = row.isActive
  form.notes = row.notes
  ;(form as any).version = row.version
  dialogOpen.value = true
}

async function onSave() {
  if (!form.mode) {
    notify.warning('请选择工资模式')
    return
  }
  saving.value = true
  try {
    if (editingId.value == null) {
      await createWagePolicy(props.factoryId, form)
      notify.success('策略已创建')
    } else {
      await updateWagePolicy(props.factoryId, editingId.value, form)
      notify.success('策略已更新')
    }
    dialogOpen.value = false
    await loadData()
  } catch (e: any) {
    const errorCode = e?.response?.data?.errorCode
    if (errorCode === 'VERSION_CONFLICT') {
      notify.warning('策略被他人修改, 刷新后重试')
      await loadData()
      dialogOpen.value = false
    }
  } finally {
    saving.value = false
  }
}

async function toggleActive(row: WagePolicy) {
  if (!row.id) return
  try {
    await updateWagePolicy(props.factoryId, row.id, {
      version: row.version,
      isActive: !row.isActive,
    })
    notify.success(row.isActive ? '已停用' : '已启用')
    await loadData()
  } catch (e: any) {
    const errorCode = e?.response?.data?.errorCode
    if (errorCode === 'VERSION_CONFLICT') {
      notify.warning('策略被他人修改, 刷新后重试')
      await loadData()
    }
  }
}

onMounted(loadData)
</script>

<style scoped>
.wage-policies-panel {
  padding: 8px 0;
}
.toolbar {
  margin-bottom: 12px;
  display: flex;
  gap: 8px;
}
</style>
