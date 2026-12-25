<!--
  InsurancePanel — Phase B Factory Config Hub sub-tab 3.

  五险一金 (社保 / 公积金) 费率配置 — 历史版本表 + 新增 ACTIVE.
-->
<template>
  <div class="insurance-panel">
    <div class="toolbar">
      <CompatButton type="primary" @click="openCreate">新增费率版本</CompatButton>
      <CompatButton @click="loadData">刷新</CompatButton>
      <CompatText v-if="active" type="success" style="margin-left: 12px">
        当前生效: {{ active.effectiveFrom }} (v{{ active.version }})
      </CompatText>
    </div>

    <CompatTable :loading="loading" :data="history" stripe>
      <CompatTableColumn prop="effectiveFrom" label="生效日期" width="120" />
      <CompatTableColumn prop="status" label="状态" width="100">
        <template #default="{ row }">
          <CompatTag v-if="row.status === 'ACTIVE'" type="success">ACTIVE</CompatTag>
          <CompatTag v-else type="info">已归档</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="个人养老" width="100">
        <template #default="{ row }">{{ (row.employeePensionRate * 100).toFixed(2) }}%</template>
      </CompatTableColumn>
      <CompatTableColumn label="单位养老" width="100">
        <template #default="{ row }">{{ (row.employerPensionRate * 100).toFixed(2) }}%</template>
      </CompatTableColumn>
      <CompatTableColumn label="个人医疗" width="100">
        <template #default="{ row }">{{ (row.employeeMedicalRate * 100).toFixed(2) }}%</template>
      </CompatTableColumn>
      <CompatTableColumn label="单位医疗" width="100">
        <template #default="{ row }">{{ (row.employerMedicalRate * 100).toFixed(2) }}%</template>
      </CompatTableColumn>
      <CompatTableColumn label="个人公积金" width="110">
        <template #default="{ row }">{{ (row.employeeProvidentFundRate * 100).toFixed(2) }}%</template>
      </CompatTableColumn>
      <CompatTableColumn label="单位公积金" width="110">
        <template #default="{ row }">{{ (row.employerProvidentFundRate * 100).toFixed(2) }}%</template>
      </CompatTableColumn>
      <CompatTableColumn prop="remark" label="备注" min-width="120" show-overflow-tooltip />
    </CompatTable>

    <CompatDialog v-model="createOpen" title="新增费率版本" width="640px">
      <CompatAlert
        type="warning"
        :closable="false"
        title="提交后老 ACTIVE 自动归档"
        description="本次提交的费率立即生效, 老 ACTIVE 版本自动改为 ARCHIVED. 历史月份工资重算按各月份生效费率计算."
        style="margin-bottom: 16px"
      />
      <CompatForm :model="createForm" label-width="160px">
        <CompatFormItem label="生效起始月" required>
          <CompatDatePicker
            :model-value="createForm.effectiveFrom"
            type="month"
            value-format="YYYY-MM-01"
            @update:model-value="(v) => { createForm.effectiveFrom = typeof v === 'string' ? v : undefined }"
          />
        </CompatFormItem>
        <CompatDivider content-position="left">养老</CompatDivider>
        <CompatFormItem label="个人养老费率">
          <CompatInputNumber v-model="createForm.employeePensionRate" :min="0" :max="1" :step="0.001" :precision="4" />
        </CompatFormItem>
        <CompatFormItem label="单位养老费率">
          <CompatInputNumber v-model="createForm.employerPensionRate" :min="0" :max="1" :step="0.001" :precision="4" />
        </CompatFormItem>
        <CompatDivider content-position="left">医疗</CompatDivider>
        <CompatFormItem label="个人医疗费率">
          <CompatInputNumber v-model="createForm.employeeMedicalRate" :min="0" :max="1" :step="0.001" :precision="4" />
        </CompatFormItem>
        <CompatFormItem label="单位医疗费率">
          <CompatInputNumber v-model="createForm.employerMedicalRate" :min="0" :max="1" :step="0.001" :precision="4" />
        </CompatFormItem>
        <CompatDivider content-position="left">失业</CompatDivider>
        <CompatFormItem label="个人失业费率">
          <CompatInputNumber v-model="createForm.employeeUnemploymentRate" :min="0" :max="1" :step="0.001" :precision="4" />
        </CompatFormItem>
        <CompatFormItem label="单位失业费率">
          <CompatInputNumber v-model="createForm.employerUnemploymentRate" :min="0" :max="1" :step="0.001" :precision="4" />
        </CompatFormItem>
        <CompatDivider content-position="left">公积金</CompatDivider>
        <CompatFormItem label="个人公积金费率">
          <CompatInputNumber v-model="createForm.employeeProvidentFundRate" :min="0" :max="0.12" :step="0.001" :precision="4" />
          <CompatText type="info" size="small" style="margin-left: 8px">(城市范围 5%-12%)</CompatText>
        </CompatFormItem>
        <CompatFormItem label="单位公积金费率">
          <CompatInputNumber v-model="createForm.employerProvidentFundRate" :min="0" :max="0.12" :step="0.001" :precision="4" />
        </CompatFormItem>
        <CompatDivider content-position="left">缴费基数</CompatDivider>
        <CompatFormItem label="缴费基数下限">
          <CompatInputNumber v-model="createForm.baseSalaryLowerBound" :min="0" :step="100" />
        </CompatFormItem>
        <CompatFormItem label="缴费基数上限">
          <CompatInputNumber v-model="createForm.baseSalaryUpperBound" :min="0" :step="100" />
        </CompatFormItem>
        <CompatFormItem label="备注">
          <CompatInput v-model="createForm.remark" type="textarea" :rows="2" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="createOpen = false">取消</CompatButton>
        <CompatButton type="primary" :loading="creating" @click="onCreate">创建并归档老版本</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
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
  CompatText,
} from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import {
  listInsurance,
  createInsurance,
  type InsuranceConfig,
} from '@/api/factoryConfigHub'

const { notify } = usePlatformAFeedback()

interface Props {
  factoryId: string
}
const props = defineProps<Props>()

const loading = ref(false)
const creating = ref(false)
const history = ref<InsuranceConfig[]>([])
const active = ref<InsuranceConfig | null>(null)
const createOpen = ref(false)
const createForm = reactive<Partial<InsuranceConfig>>({
  employeePensionRate: 0.08,
  employerPensionRate: 0.16,
  employeeMedicalRate: 0.02,
  employerMedicalRate: 0.08,
  employeeUnemploymentRate: 0.005,
  employerUnemploymentRate: 0.005,
  employeeProvidentFundRate: 0.08,
  employerProvidentFundRate: 0.08,
})

async function loadData() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await listInsurance(props.factoryId)
    if (res.success && res.data) {
      history.value = res.data.history || []
      active.value = res.data.active || null
    }
  } finally {
    loading.value = false
  }
}

function openCreate() {
  if (active.value) {
    // Prefill from current ACTIVE
    Object.assign(createForm, {
      employeePensionRate: active.value.employeePensionRate,
      employerPensionRate: active.value.employerPensionRate,
      employeeMedicalRate: active.value.employeeMedicalRate,
      employerMedicalRate: active.value.employerMedicalRate,
      employeeUnemploymentRate: active.value.employeeUnemploymentRate,
      employerUnemploymentRate: active.value.employerUnemploymentRate,
      employeeProvidentFundRate: active.value.employeeProvidentFundRate,
      employerProvidentFundRate: active.value.employerProvidentFundRate,
      baseSalaryLowerBound: active.value.baseSalaryLowerBound,
      baseSalaryUpperBound: active.value.baseSalaryUpperBound,
    })
  }
  createForm.effectiveFrom = new Date().toISOString().slice(0, 8) + '01'
  createForm.remark = ''
  createOpen.value = true
}

async function onCreate() {
  if (!createForm.effectiveFrom) {
    notify.warning('请选择生效起始月')
    return
  }
  creating.value = true
  try {
    const res = await createInsurance(props.factoryId, createForm)
    if (res.success) {
      notify.success('费率版本已新增, 老版本自动归档')
      createOpen.value = false
      await loadData()
    }
  } finally {
    creating.value = false
  }
}

onMounted(loadData)
</script>

<style scoped>
.insurance-panel {
  padding: 8px 0;
}
.toolbar {
  margin-bottom: 12px;
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
