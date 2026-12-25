<!--
  HrInsuranceEditor — Canvas Phase BCP3 (2026-05-22).

  P3 半-Canvas-ed: 包装 HrInsuranceConfig entity (#833 follow-up).

  Backend: /api/mobile/{factoryId}/canvas-hr-insurance
  防呆 (Rule 1+2+5):
    - rate 字段范围 [0, 0.30] 显示在 input 旁
    - factory 最多 1 条 ACTIVE (新建会自动 ARCHIVED 旧)
    - 不能删 ACTIVE (UI 直接 disable + tooltip)
-->
<template>
  <div class="hr-insurance-editor">
    <div class="panel-header">
      <h3>五险一金费率</h3>
      <div class="panel-actions">
        <CompatTag size="small" type="info">factoryId: {{ factoryId }}</CompatTag>
        <CompatButton size="small" @click="loadList" :disabled="loading">刷新</CompatButton>
        <CompatButton type="primary" size="small" @click="onCreate">新建配置</CompatButton>
      </div>
    </div>

    <CompatAlert v-if="hasActive" type="success" :closable="false" style="margin-bottom: 12px">
      当前生效配置: 自 {{ activeConfig?.effectiveFrom }} 起
      ({{ activeConfig?.remark || '默认' }})
    </CompatAlert>
    <CompatAlert v-else type="warning" :closable="false" style="margin-bottom: 12px">
      尚未配置费率, 请点击 "新建配置" 进行初始化
    </CompatAlert>

    <CompatTable :loading="loading" :data="configs" stripe style="width: 100%"
              empty-text="暂无配置">
      <CompatTableColumn prop="effectiveFrom" label="生效起始月" min-width="120" />
      <CompatTableColumn prop="status" label="状态" width="100">
        <template #default="{ row }">
          <CompatTag :type="row.status === 'ACTIVE' ? 'success' : 'info'" size="small">
            {{ row.status === 'ACTIVE' ? '当前生效' : '已归档' }}
          </CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="个人养老" width="100">
        <template #default="{ row }">{{ formatPct(row.employeePensionRate) }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="单位养老" width="100">
        <template #default="{ row }">{{ formatPct(row.employerPensionRate) }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="个人医疗" width="100">
        <template #default="{ row }">{{ formatPct(row.employeeMedicalRate) }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="单位医疗" width="100">
        <template #default="{ row }">{{ formatPct(row.employerMedicalRate) }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="个人公积金" width="110">
        <template #default="{ row }">{{ formatPct(row.employeeProvidentFundRate) }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="单位公积金" width="110">
        <template #default="{ row }">{{ formatPct(row.employerProvidentFundRate) }}</template>
      </CompatTableColumn>
      <CompatTableColumn prop="remark" label="备注" min-width="160" show-overflow-tooltip />
      <CompatTableColumn label="操作" width="160" fixed="right">
        <template #default="{ row }">
          <CompatButton size="small" type="primary" link @click="onEdit(row)">查看/编辑</CompatButton>
          <CompatTooltip v-if="row.status === 'ACTIVE'" content="不能删除当前生效配置" placement="top">
            <span>
              <CompatButton size="small" type="danger" link disabled>删除</CompatButton>
            </span>
          </CompatTooltip>
          <CompatButton v-else size="small" type="danger" link @click="onDelete(row)">删除</CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <!-- Edit / Create Dialog -->
    <CompatDialog v-model="dialogVisible"
               :title="dialogMode === 'create' ? '新建费率配置' : '编辑费率配置'"
               width="700px" :close-on-click-modal="false">
      <CompatAlert v-if="dialogMode === 'create' && hasActive"
                type="warning" :closable="false" style="margin-bottom: 12px">
        新建会把当前生效配置自动改为 ARCHIVED (factory 最多 1 条 ACTIVE)
      </CompatAlert>
      <CompatForm :model="editForm" :rules="formRules" ref="formRef" label-width="140px">
        <CompatFormItem label="生效起始月" prop="effectiveFrom">
          <CompatDatePicker v-model="editForm.effectiveFrom" type="date" value-format="YYYY-MM-DD"
                          placeholder="选择月初日期" style="width: 100%" />
        </CompatFormItem>

        <CompatDivider content-position="left">养老保险 (范围 0-30%)</CompatDivider>
        <CompatFormItem label="个人养老" prop="employeePensionRate">
          <CompatInputNumber
            :model-value="editForm.employeePensionRate == null ? undefined : Number(editForm.employeePensionRate)"
            :min="0" :max="0.30" :step="0.005" :precision="4"
            @update:model-value="editForm.employeePensionRate = $event"
          />
          <span class="form-hint">{{ formatPct(editForm.employeePensionRate) }}</span>
        </CompatFormItem>
        <CompatFormItem label="单位养老" prop="employerPensionRate">
          <CompatInputNumber
            :model-value="editForm.employerPensionRate == null ? undefined : Number(editForm.employerPensionRate)"
            :min="0" :max="0.30" :step="0.005" :precision="4"
            @update:model-value="editForm.employerPensionRate = $event"
          />
          <span class="form-hint">{{ formatPct(editForm.employerPensionRate) }}</span>
        </CompatFormItem>

        <CompatDivider content-position="left">医疗保险 (范围 0-30%)</CompatDivider>
        <CompatFormItem label="个人医疗" prop="employeeMedicalRate">
          <CompatInputNumber
            :model-value="editForm.employeeMedicalRate == null ? undefined : Number(editForm.employeeMedicalRate)"
            :min="0" :max="0.30" :step="0.005" :precision="4"
            @update:model-value="editForm.employeeMedicalRate = $event"
          />
          <span class="form-hint">{{ formatPct(editForm.employeeMedicalRate) }}</span>
        </CompatFormItem>
        <CompatFormItem label="单位医疗" prop="employerMedicalRate">
          <CompatInputNumber
            :model-value="editForm.employerMedicalRate == null ? undefined : Number(editForm.employerMedicalRate)"
            :min="0" :max="0.30" :step="0.005" :precision="4"
            @update:model-value="editForm.employerMedicalRate = $event"
          />
        </CompatFormItem>

        <CompatDivider content-position="left">失业保险</CompatDivider>
        <CompatFormItem label="个人失业" prop="employeeUnemploymentRate">
          <CompatInputNumber
            :model-value="editForm.employeeUnemploymentRate == null ? undefined : Number(editForm.employeeUnemploymentRate)"
            :min="0" :max="0.30" :step="0.001" :precision="4"
            @update:model-value="editForm.employeeUnemploymentRate = $event"
          />
        </CompatFormItem>
        <CompatFormItem label="单位失业" prop="employerUnemploymentRate">
          <CompatInputNumber
            :model-value="editForm.employerUnemploymentRate == null ? undefined : Number(editForm.employerUnemploymentRate)"
            :min="0" :max="0.30" :step="0.001" :precision="4"
            @update:model-value="editForm.employerUnemploymentRate = $event"
          />
        </CompatFormItem>

        <CompatDivider content-position="left">公积金 (城市 5%-12%)</CompatDivider>
        <CompatFormItem label="个人公积金" prop="employeeProvidentFundRate">
          <CompatInputNumber
            :model-value="editForm.employeeProvidentFundRate == null ? undefined : Number(editForm.employeeProvidentFundRate)"
            :min="0" :max="0.30" :step="0.005" :precision="4"
            @update:model-value="editForm.employeeProvidentFundRate = $event"
          />
          <span class="form-hint">{{ formatPct(editForm.employeeProvidentFundRate) }}</span>
        </CompatFormItem>
        <CompatFormItem label="单位公积金" prop="employerProvidentFundRate">
          <CompatInputNumber
            :model-value="editForm.employerProvidentFundRate == null ? undefined : Number(editForm.employerProvidentFundRate)"
            :min="0" :max="0.30" :step="0.005" :precision="4"
            @update:model-value="editForm.employerProvidentFundRate = $event"
          />
        </CompatFormItem>

        <CompatDivider content-position="left">缴费基数 (可选)</CompatDivider>
        <CompatFormItem label="基数下限">
          <CompatInputNumber
            :model-value="editForm.baseSalaryLowerBound == null ? undefined : Number(editForm.baseSalaryLowerBound)"
            :min="0" :precision="2" placeholder="留空 = 不限制"
            @update:model-value="editForm.baseSalaryLowerBound = $event ?? null"
          />
          <span class="form-hint">通常城市最低工资 60%</span>
        </CompatFormItem>
        <CompatFormItem label="基数上限">
          <CompatInputNumber
            :model-value="editForm.baseSalaryUpperBound == null ? undefined : Number(editForm.baseSalaryUpperBound)"
            :min="0" :precision="2" placeholder="留空 = 不限制"
            @update:model-value="editForm.baseSalaryUpperBound = $event ?? null"
          />
          <span class="form-hint">通常城市平均工资 3 倍</span>
        </CompatFormItem>

        <CompatFormItem label="备注">
          <CompatInput v-model="editForm.remark" type="textarea" :rows="2"
                    maxlength="500" show-word-limit />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="saving" @click="onSubmit">保存</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import {
  CompatAlert,
  CompatButton,
  CompatDatePicker,
  CompatDialog,
  CompatDivider,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  CompatTooltip,
  type CompatFormInstance,
  type CompatFormRules,
} from '@/components/compat'
import { usePlatformBFeedback } from '@/views/platform/platformBFeedback'
import { canvasHrInsuranceApi, type HrInsuranceConfig } from '@/api/canvasHrInsurance'

interface Props {
  factoryId: string
}
const props = defineProps<Props>()
const { notify, confirmBox } = usePlatformBFeedback()

const loading = ref(false)
const saving = ref(false)
const configs = ref<HrInsuranceConfig[]>([])

const activeConfig = computed(() => configs.value.find(c => c.status === 'ACTIVE'))
const hasActive = computed(() => activeConfig.value !== undefined)

const dialogVisible = ref(false)
const dialogMode = ref<'create' | 'edit'>('create')
const formRef = ref<CompatFormInstance>()
const editForm = ref<Partial<HrInsuranceConfig>>(blankForm())
const currentEditId = ref<string | null>(null)
const currentEditVersion = ref<number | undefined>(undefined)

const formRules: CompatFormRules = {
  effectiveFrom: [{ required: true, message: '请选择生效起始月', trigger: 'change' }],
  employeePensionRate: [{ required: true, message: '必填', trigger: 'change' }],
  employerPensionRate: [{ required: true, message: '必填', trigger: 'change' }],
  employeeMedicalRate: [{ required: true, message: '必填', trigger: 'change' }],
  employerMedicalRate: [{ required: true, message: '必填', trigger: 'change' }],
  employeeUnemploymentRate: [{ required: true, message: '必填', trigger: 'change' }],
  employerUnemploymentRate: [{ required: true, message: '必填', trigger: 'change' }],
  employeeProvidentFundRate: [{ required: true, message: '必填', trigger: 'change' }],
  employerProvidentFundRate: [{ required: true, message: '必填', trigger: 'change' }],
}

function blankForm(): Partial<HrInsuranceConfig> {
  return {
    employeePensionRate: 0.08,
    employerPensionRate: 0.16,
    employeeMedicalRate: 0.02,
    employerMedicalRate: 0.08,
    employeeUnemploymentRate: 0.005,
    employerUnemploymentRate: 0.005,
    employeeProvidentFundRate: 0.08,
    employerProvidentFundRate: 0.08,
    effectiveFrom: '',
    remark: '',
  }
}

function formatPct(v: unknown): string {
  if (v == null || v === '') return ''
  const n = typeof v === 'number' ? v : parseFloat(String(v))
  if (Number.isNaN(n)) return ''
  return (n * 100).toFixed(2) + '%'
}

async function loadList() {
  loading.value = true
  try {
    const resp = await canvasHrInsuranceApi.list(props.factoryId)
    configs.value = resp.data || []
  } catch (e: any) {
    notify.error({
      message: e?.response?.data?.message || '加载失败',
      duration: 0, showClose: true,
    })
  } finally {
    loading.value = false
  }
}

function onCreate() {
  dialogMode.value = 'create'
  editForm.value = blankForm()
  currentEditId.value = null
  currentEditVersion.value = undefined
  dialogVisible.value = true
}

function onEdit(row: HrInsuranceConfig) {
  dialogMode.value = 'edit'
  editForm.value = {
    ...row,
    employeePensionRate: Number(row.employeePensionRate),
    employerPensionRate: Number(row.employerPensionRate),
    employeeMedicalRate: Number(row.employeeMedicalRate),
    employerMedicalRate: Number(row.employerMedicalRate),
    employeeUnemploymentRate: Number(row.employeeUnemploymentRate),
    employerUnemploymentRate: Number(row.employerUnemploymentRate),
    employeeProvidentFundRate: Number(row.employeeProvidentFundRate),
    employerProvidentFundRate: Number(row.employerProvidentFundRate),
    baseSalaryLowerBound: row.baseSalaryLowerBound ? Number(row.baseSalaryLowerBound) : undefined,
    baseSalaryUpperBound: row.baseSalaryUpperBound ? Number(row.baseSalaryUpperBound) : undefined,
  }
  currentEditId.value = row.id
  currentEditVersion.value = row.optLockVersion
  dialogVisible.value = true
}

async function onSubmit() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    saving.value = true
    try {
      if (dialogMode.value === 'create') {
        await canvasHrInsuranceApi.create(props.factoryId, editForm.value)
        notify.success('费率配置已创建')
      } else if (currentEditId.value) {
        await canvasHrInsuranceApi.update(props.factoryId, currentEditId.value, {
          ...editForm.value,
          version: currentEditVersion.value,
        })
        notify.success('费率配置已更新')
      }
      dialogVisible.value = false
      await loadList()
    } catch (e: any) {
      notify.error({
        message: e?.response?.data?.message || '保存失败',
        duration: 0, showClose: true,
      })
    } finally {
      saving.value = false
    }
  })
}

async function onDelete(row: HrInsuranceConfig) {
  try {
    await confirmBox(
      `确认删除 ${row.effectiveFrom} 生效的归档配置 ?`,
      '提示',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await canvasHrInsuranceApi.remove(props.factoryId, row.id)
    notify.success('已删除')
    await loadList()
  } catch (e: any) {
    notify.error({
      message: e?.response?.data?.message || '删除失败',
      duration: 0, showClose: true,
    })
  }
}

onMounted(loadList)
</script>

<style scoped>
.hr-insurance-editor { padding: 16px; }
.panel-header {
  display: flex; align-items: center; justify-content: space-between;
  margin-bottom: 16px;
}
.panel-header h3 { margin: 0; }
.panel-actions { display: flex; gap: 8px; align-items: center; }
.form-hint { font-size: 12px; color: var(--cs-muted); margin-left: 8px; }
</style>
