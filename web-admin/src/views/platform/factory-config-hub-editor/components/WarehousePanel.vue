<!--
  WarehousePanel — Factory Config Hub sub-tab: 仓库管理.

  超级管理员（factory_super_admin / permission_admin）专用面板：
    - 新建仓库（code 必填，per-factory 唯一；duplicate → 409 sticky toast）
    - 编辑仓库（code 不可改，可改 name/type/isActive）
    - 停用仓库（软删除）
    - 套用模板（六扇门含盐化7仓 preset / 自选仓型勾选建仓）

  Backend: FactoryWarehouseController @ /api/mobile/{factoryId}/factory/warehouses
  Role gate: factory_super_admin / permission_admin (backend @RequireRole)

  Fool-proof 防呆：
    - 提交前 validate()，必填项红点提示
    - 套模板预览"将创建 N 仓（已存在跳过）"
    - 409 duplicate → sticky error toast (duration:0 + showClose)
    - 停用前 confirmBox 确认
-->
<template>
  <div class="warehouse-panel">
    <!-- 工具栏 -->
    <div class="toolbar">
      <CompatButton type="primary" @click="openCreate">新建仓库</CompatButton>
      <CompatButton @click="openTemplate">套用模板</CompatButton>
      <CompatButton @click="loadData">刷新</CompatButton>
    </div>

    <!-- 仓库列表 -->
    <CompatTable :loading="loading" :data="rows" stripe>
      <CompatTableColumn prop="code" label="仓库编码" width="140" />
      <CompatTableColumn prop="name" label="仓库名称" min-width="140" />
      <CompatTableColumn prop="type" label="仓库类型" width="140">
        <template #default="{ row }">
          {{ WAREHOUSE_TYPE_LABELS[String(row.type) as WarehouseType] || row.type }}
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="isActive" label="状态" width="90">
        <template #default="{ row }">
          <CompatTag :type="row.isActive ? 'success' : 'info'" size="small">
            {{ row.isActive ? '启用' : '停用' }}
          </CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="操作" width="160" fixed="right">
        <template #default="{ row }">
          <CompatButton size="small" @click="openEdit(row)">编辑</CompatButton>
          <CompatButton size="small" type="danger" plain @click="onDelete(row)">停用</CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <!-- 默认仓用途配置 -->
    <CompatDivider content-position="left">默认仓用途配置</CompatDivider>
    <div class="defaults-section relative" :aria-busy="defaultsLoading ? 'true' : undefined">
      <div v-if="defaultsLoading" class="defaults-loading-overlay">
        <UIcon name="i-lucide-loader-circle" class="animate-spin text-xl" />
      </div>
      <CompatForm label-width="220px" class="defaults-form">
        <CompatFormItem
          v-for="purpose in WAREHOUSE_DEFAULT_PURPOSE_KEYS"
          :key="purpose"
          :label="WAREHOUSE_DEFAULT_PURPOSE_LABELS[purpose]"
        >
          <CompatSelect
            v-model="defaultsForm[purpose]"
            clearable
            placeholder="未配置（用系统默认仓）"
            style="width: 320px"
          >
            <CompatOption
              v-for="w in rows"
              :key="w.id"
              :label="`${w.name} (${w.code})`"
              :value="w.id"
            />
          </CompatSelect>
        </CompatFormItem>
      </CompatForm>
      <div class="defaults-hint">
        <CompatText type="info" size="small">
          留空 = 用系统默认仓（采购入库默认物流仓 WH-LOG；生产成品用生产仓；研发用研发库）。配置「采购入库默认仓」后，采购收货入库自动进所选仓（如原料仓/主仓），不影响销售出货与生产报工。
        </CompatText>
      </div>
      <div class="defaults-actions">
        <CompatButton type="primary" :loading="defaultsSaving" @click="onSaveDefaults">
          保存默认仓配置
        </CompatButton>
      </div>
    </div>

    <!-- 新建 / 编辑 Dialog -->
    <CompatDialog v-model="dialogOpen" :title="dialogTitle" width="480px">
      <CompatForm ref="formRef" :model="form" :rules="formRules" label-width="100px">
        <CompatFormItem label="仓库编码" prop="code">
          <CompatInput
            v-model="form.code"
            :disabled="editingId != null"
            placeholder="例: WH-RAW / SALTED-01"
            maxlength="32"
          />
        </CompatFormItem>
        <CompatFormItem label="仓库名称" prop="name">
          <CompatInput v-model="form.name" placeholder="例: 原料仓 / 盐化仓代加工" maxlength="100" />
        </CompatFormItem>
        <CompatFormItem label="仓库类型" prop="type">
          <CompatSelect v-model="form.type" placeholder="选择仓库类型" style="width: 100%">
            <CompatOption
              v-for="(label, val) in WAREHOUSE_TYPE_LABELS"
              :key="val"
              :label="label"
              :value="val"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="启用状态">
          <CompatSwitch v-model="form.isActive" />
        </CompatFormItem>
        <CompatFormItem label="备注">
          <CompatInput v-model="form.remarks" type="textarea" :rows="2" maxlength="200" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogOpen = false">取消</CompatButton>
        <CompatButton type="primary" :loading="saving" @click="onSave">保存</CompatButton>
      </template>
    </CompatDialog>

    <!-- 套模板 Dialog -->
    <CompatDialog v-model="templateDialogOpen" title="套用仓库模板" width="560px">
      <div class="template-options">
        <!-- 选项 1：六扇门含盐化代加工预设 -->
        <UCard
          variant="outline"
          :class="['template-card', { selected: templateMode === 'preset' }]"
          @click="templateMode = 'preset'"
        >
          <template #header>
            <div class="template-card-header">
              <CompatRadio
                :model-value="templateMode"
                value="preset"
                @update:model-value="() => { templateMode = 'preset' }"
              >
                <strong>含盐化代加工预设 (7 仓)</strong>
              </CompatRadio>
            </div>
          </template>
          <table class="template-preset-table">
            <tbody>
              <tr v-for="item in LIUSHANMEN_SALTED_TEMPLATE" :key="item.code">
                <td class="preset-code">{{ item.code }}</td>
                <td>{{ item.name }}</td>
                <td class="preset-type">
                  <CompatText type="info" size="small">{{ WAREHOUSE_TYPE_LABELS[String(item.type) as WarehouseType] }}</CompatText>
                </td>
              </tr>
            </tbody>
          </table>
        </UCard>

        <!-- 选项 2：自选仓型 -->
        <UCard
          variant="outline"
          :class="['template-card', { selected: templateMode === 'custom' }]"
          @click="templateMode = 'custom'"
        >
          <template #header>
            <div class="template-card-header">
              <CompatRadio
                :model-value="templateMode"
                value="custom"
                @update:model-value="() => { templateMode = 'custom' }"
              >
                <strong>全仓型按需勾选</strong>
              </CompatRadio>
            </div>
          </template>
          <div class="custom-types">
            <div
              v-for="(defaults, typeKey) in WAREHOUSE_TYPE_DEFAULTS"
              :key="typeKey"
              class="custom-type-row"
            >
              <CompatCheckbox
                v-model="customSelected[typeKey as WarehouseType]"
                :disabled="templateMode !== 'custom'"
              >
                <span class="type-label">{{ WAREHOUSE_TYPE_LABELS[String(typeKey) as WarehouseType] }}</span>
              </CompatCheckbox>
              <template v-if="customSelected[typeKey as WarehouseType] && templateMode === 'custom'">
                <CompatInput
                  v-model="customEdits[typeKey as WarehouseType].code"
                  size="small"
                  placeholder="编码"
                  style="width: 100px; margin-left: 8px"
                  maxlength="32"
                />
                <CompatInput
                  v-model="customEdits[typeKey as WarehouseType].name"
                  size="small"
                  placeholder="名称"
                  style="width: 120px; margin-left: 6px"
                  maxlength="100"
                />
              </template>
            </div>
          </div>
        </UCard>
      </div>

      <!-- 预览行 -->
      <div class="template-preview">
        <CompatText type="info">
          将创建 <strong>{{ previewCount }}</strong> 个仓库（已存在的自动跳过）
        </CompatText>
      </div>

      <template #footer>
        <CompatButton @click="templateDialogOpen = false">取消</CompatButton>
        <CompatButton
          type="primary"
          :loading="applyingTemplate"
          :disabled="previewCount === 0"
          @click="onApplyTemplate"
        >
          确认套用
        </CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import {
  CompatButton,
  CompatCheckbox,
  CompatDialog,
  CompatDivider,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatRadio,
  CompatSelect,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  CompatText,
} from '@/components/compat'
import type { CompatFormInstance as FormInstance, CompatFormRules as FormRules } from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import {
  listWarehouses,
  createWarehouse,
  updateWarehouse,
  deleteWarehouse,
  applyWarehouseTemplate,
  getWarehouseDefaults,
  saveWarehouseDefaults,
  deleteWarehouseDefault,
  WAREHOUSE_TYPE_LABELS,
  WAREHOUSE_TYPE_DEFAULTS,
  WAREHOUSE_DEFAULT_PURPOSE_LABELS,
  LIUSHANMEN_SALTED_TEMPLATE,
  type FactoryWarehouse,
  type WarehouseType,
  type WarehouseSpec,
  type WarehouseDefaultPurpose,
} from '@/api/factoryWarehouse'

interface Props {
  factoryId: string
}
const props = defineProps<Props>()
const { notify, confirmBox } = usePlatformAFeedback()

// ==================== List state ====================

const loading = ref(false)
const rows = ref<FactoryWarehouse[]>([])

async function loadData() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await listWarehouses(props.factoryId)
    if (res.success && res.data) rows.value = res.data
  } finally {
    loading.value = false
  }
}

// ==================== Create / Edit dialog ====================

const dialogOpen = ref(false)
const saving = ref(false)
const editingId = ref<string | null>(null)
const formRef = ref<FormInstance>()

const dialogTitle = computed(() => editingId.value == null ? '新建仓库' : '编辑仓库')

const form = reactive<{
  code: string
  name: string
  type: WarehouseType | ''
  isActive: boolean
  remarks: string
}>({
  code: '',
  name: '',
  type: '',
  isActive: true,
  remarks: '',
})

const formRules: FormRules = {
  code: [{ required: true, message: '仓库编码不能为空', trigger: 'blur' }],
  name: [{ required: true, message: '仓库名称不能为空', trigger: 'blur' }],
  type: [{ required: true, message: '请选择仓库类型', trigger: 'change' }],
}

function openCreate() {
  editingId.value = null
  Object.assign(form, { code: '', name: '', type: '' as WarehouseType, isActive: true, remarks: '' })
  dialogOpen.value = true
  // reset validation state after dialog opens
}

function openEdit(row: FactoryWarehouse) {
  editingId.value = row.id
  Object.assign(form, {
    code: row.code,
    name: row.name,
    type: row.type,
    isActive: row.isActive,
    remarks: row.remarks || '',
  })
  dialogOpen.value = true
}

async function onSave() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  saving.value = true
  try {
    if (editingId.value == null) {
      await createWarehouse(props.factoryId, {
        code: form.code,
        name: form.name,
        type: form.type as WarehouseType,
        isActive: form.isActive,
        remarks: form.remarks || undefined,
      })
      notify.success('仓库已创建')
    } else {
      await updateWarehouse(props.factoryId, editingId.value, {
        name: form.name,
        type: form.type as WarehouseType,
        isActive: form.isActive,
        remarks: form.remarks || undefined,
      })
      notify.success('仓库已更新')
    }
    dialogOpen.value = false
    await loadData()
  } catch (e: any) {
    const errCode = e?.response?.data?.errorCode
    const msg = e?.response?.data?.message || '操作失败'
    if (errCode === 'WAREHOUSE_CODE_DUPLICATE' || e?.response?.status === 409) {
      notify.error({ message: msg, duration: 0, showClose: true })
    }
    // other errors handled by axios interceptor
  } finally {
    saving.value = false
  }
}

// ==================== Delete (soft) ====================

async function onDelete(row: FactoryWarehouse) {
  await confirmBox(
    `确认停用仓库「${row.name}（${row.code}）」？停用后不影响现有业务数据，可随时联系管理员恢复。`,
    '停用仓库',
    { confirmButtonText: '确认停用', cancelButtonText: '取消', type: 'warning' },
  )
  try {
    await deleteWarehouse(props.factoryId, row.id)
    notify.success(`仓库 ${row.code} 已停用`)
    await loadData()
  } catch {
    // axios interceptor handles error toast
  }
}

// ==================== Template dialog ====================

const templateDialogOpen = ref(false)
const applyingTemplate = ref(false)
const templateMode = ref<'preset' | 'custom'>('preset')

// Custom mode: checkbox state + editable code/name
const customSelected = reactive<Record<WarehouseType, boolean>>(
  Object.fromEntries(
    Object.keys(WAREHOUSE_TYPE_DEFAULTS).map((k) => [k, false]),
  ) as Record<WarehouseType, boolean>,
)

const customEdits = reactive<Record<WarehouseType, { code: string; name: string }>>(
  Object.fromEntries(
    Object.entries(WAREHOUSE_TYPE_DEFAULTS).map(([k, v]) => [k, { code: v.code, name: v.name }]),
  ) as Record<WarehouseType, { code: string; name: string }>,
)

const previewCount = computed(() => {
  if (templateMode.value === 'preset') return LIUSHANMEN_SALTED_TEMPLATE.length
  return Object.entries(customSelected).filter(([, v]) => v).length
})

function openTemplate() {
  templateMode.value = 'preset'
  // reset custom selections
  for (const k of Object.keys(customSelected)) {
    customSelected[k as WarehouseType] = false
  }
  // reset edits to defaults
  for (const [k, v] of Object.entries(WAREHOUSE_TYPE_DEFAULTS)) {
    customEdits[k as WarehouseType].code = v.code
    customEdits[k as WarehouseType].name = v.name
  }
  templateDialogOpen.value = true
}

async function onApplyTemplate() {
  applyingTemplate.value = true
  try {
    let body: Parameters<typeof applyWarehouseTemplate>[1]

    if (templateMode.value === 'preset') {
      body = { templateKey: 'LIUSHANMEN_SALTED' }
    } else {
      const warehouses: WarehouseSpec[] = Object.entries(customSelected)
        .filter(([, v]) => v)
        .map(([k]) => ({
          code: customEdits[k as WarehouseType].code,
          name: customEdits[k as WarehouseType].name,
          type: k as WarehouseType,
        }))
      body = { templateKey: null, warehouses }
    }

    const res = await applyWarehouseTemplate(props.factoryId, body)
    if (res.success && res.data) {
      const { created, skipped } = res.data
      notify.success(`套模板完成：新建 ${created} 个，跳过 ${skipped} 个（已存在）`)
    }
    templateDialogOpen.value = false
    await loadData()
  } catch {
    // axios interceptor handles error toast
  } finally {
    applyingTemplate.value = false
  }
}

// ==================== 默认仓用途配置 ====================

// 用途拆分 Part A (2026-07-02): 仅暴露 PURCHASE_INBOUND_DEFAULT（单调用点，配置安全）。
// SALES_OUTBOUND_DEFAULT / PRODUCTION_RAW_DEFAULT 暂不暴露（feature-flag off）——
//   deferred until all sales-outbound + production-raw write-path sites are consistently
//   repointed（销售发货实扣/批次校验/FEFO 预留 + 生产领料写路径仍走 resolveLogisticsId→WH-LOG）。
//   见 spec Part A follow-up。隐藏后这两个 purpose 永不会被写入 → resolver 恒 fallback WH-LOG，
//   与未重指的写路径保持读/写一致，无库存不足假象 landmine。
// 枚举值/labels/表单 Record 仍保留全部 6 项（type/backward-compat），仅此渲染列表收窄。
const WAREHOUSE_DEFAULT_PURPOSE_KEYS: WarehouseDefaultPurpose[] = [
  'PURCHASE_INBOUND_DEFAULT',
  'WORKSHOP_DEFAULT',
  'RD_DEFAULT',
  'LOGISTICS_DEFAULT',
]

const defaultsLoading = ref(false)
const defaultsSaving = ref(false)

const defaultsForm = reactive<Record<WarehouseDefaultPurpose, string | undefined>>({
  LOGISTICS_DEFAULT: undefined,
  WORKSHOP_DEFAULT: undefined,
  RD_DEFAULT: undefined,
  PURCHASE_INBOUND_DEFAULT: undefined,
  SALES_OUTBOUND_DEFAULT: undefined,
  PRODUCTION_RAW_DEFAULT: undefined,
})

// 上次从后端加载到的已持久化映射快照，用来判断"清空但保存"时后端是否真的能删除。
const persistedDefaults = reactive<Record<WarehouseDefaultPurpose, string | undefined>>({
  LOGISTICS_DEFAULT: undefined,
  WORKSHOP_DEFAULT: undefined,
  RD_DEFAULT: undefined,
  PURCHASE_INBOUND_DEFAULT: undefined,
  SALES_OUTBOUND_DEFAULT: undefined,
  PRODUCTION_RAW_DEFAULT: undefined,
})

async function loadDefaults() {
  if (!props.factoryId) return
  defaultsLoading.value = true
  try {
    const res = await getWarehouseDefaults(props.factoryId)
    for (const key of WAREHOUSE_DEFAULT_PURPOSE_KEYS) {
      defaultsForm[key] = undefined
      persistedDefaults[key] = undefined
    }
    if (res.success && res.data) {
      for (const item of res.data) {
        defaultsForm[item.purpose] = item.warehouseId
        persistedDefaults[item.purpose] = item.warehouseId
      }
    }
  } finally {
    defaultsLoading.value = false
  }
}

async function onSaveDefaults() {
  const specs = WAREHOUSE_DEFAULT_PURPOSE_KEYS
    .filter((key) => !!defaultsForm[key])
    .map((key) => ({ purpose: key, warehouseId: defaultsForm[key] as string }))

  // 用户清空了某个"已配置"用途 → 调用后端 DELETE 真正移除映射，回退系统默认仓。
  const clearedPurposes = WAREHOUSE_DEFAULT_PURPOSE_KEYS.filter(
    (key) => persistedDefaults[key] && !defaultsForm[key],
  )

  if (specs.length === 0 && clearedPurposes.length === 0) {
    notify.info('未做任何修改')
    return
  }

  defaultsSaving.value = true
  try {
    if (specs.length > 0) {
      await saveWarehouseDefaults(props.factoryId, specs)
    }
    // 逐个清除被移除的用途（DELETE 幂等，回退系统默认仓）
    for (const purpose of clearedPurposes) {
      await deleteWarehouseDefault(props.factoryId, purpose)
    }
    notify.success('默认仓配置已保存')
    await loadDefaults()
  } catch {
    // axios interceptor handles error toast (e.g. 400 仓库不存在或不属于当前工厂)
  } finally {
    defaultsSaving.value = false
  }
}

onMounted(() => {
  loadData()
  loadDefaults()
})
</script>

<style scoped>
.warehouse-panel {
  padding: 8px 0;
}
.toolbar {
  margin-bottom: 12px;
  display: flex;
  gap: 8px;
}
.template-options {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.template-card {
  cursor: pointer;
  border: 2px solid transparent;
  transition: border-color 0.2s, box-shadow 0.2s;
}
.template-card:hover {
  box-shadow: 0 2px 12px 0 rgb(0 0 0 / 8%);
}
.template-card.selected {
  border-color: var(--el-color-primary);
}
.template-card-header {
  display: flex;
  align-items: center;
  gap: 8px;
}
.template-preset-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.template-preset-table td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--cs-border);
}
.template-preset-table tr:last-child td {
  border-bottom: none;
}
.preset-code {
  width: 120px;
}
.preset-type {
  width: 120px;
}
.defaults-loading-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgb(255 255 255 / 70%);
}
.custom-types {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.custom-type-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}
.type-label {
  min-width: 80px;
}
.template-preview {
  margin-top: 12px;
  padding: 8px 12px;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}
.defaults-section {
  padding: 4px 0 8px;
}
.defaults-form {
  max-width: 480px;
}
.defaults-hint {
  margin: 4px 0 12px;
}
.defaults-actions {
  display: flex;
  gap: 8px;
}
</style>
