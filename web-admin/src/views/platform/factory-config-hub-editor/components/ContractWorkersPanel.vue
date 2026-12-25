<!--
  TempWorkersPanel — Phase B Factory Config Hub sub-tab 2.

  List + create + convert-to-permanent temp worker records.
-->
<template>
  <div class="temp-workers-panel">
    <div class="toolbar">
      <CompatButton type="primary" @click="openCreate">新增临时工</CompatButton>
      <CompatButton @click="loadData">刷新</CompatButton>
    </div>

    <CompatTable :loading="loading" :data="rows" stripe>
      <CompatTableColumn prop="workerId" label="员工ID" width="100" />
      <CompatTableColumn prop="hireDate" label="入职日期" width="120" />
      <CompatTableColumn prop="expectedEndDate" label="预计结束" width="120" />
      <CompatTableColumn label="状态" width="120">
        <template #default="{ row }">
          <CompatTag v-if="row.convertedToPermanent" type="success">已转正</CompatTag>
          <CompatTag v-else type="warning">临时工</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="currentSkillLevel" label="技能等级" width="100" />
      <CompatTableColumn prop="avgEfficiency" label="平均效率" width="100">
        <template #default="{ row }">
          {{ (row.avgEfficiency * 100).toFixed(1) }}%
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="reliabilityScore" label="可靠性" width="100">
        <template #default="{ row }">
          {{ (row.reliabilityScore * 100).toFixed(1) }}%
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="daysEmployed" label="在职天" width="100" />
      <CompatTableColumn label="操作" width="150" fixed="right">
        <template #default="{ row }">
          <CompatButton
            v-if="!row.convertedToPermanent"
            type="success"
            size="small"
            @click="onConvert(row)"
          >
            转正
          </CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <CompatDialog v-model="createOpen" title="新增临时工记录" width="500px">
      <CompatForm :model="createForm" label-width="120px">
        <CompatFormItem label="员工 ID" required>
          <CompatInputNumber v-model="createForm.workerId" :min="1" />
        </CompatFormItem>
        <CompatFormItem label="入职日期" required>
          <CompatDatePicker
            :model-value="createForm.hireDate"
            type="date"
            value-format="YYYY-MM-DD"
            @update:model-value="(v) => { createForm.hireDate = typeof v === 'string' ? v : undefined }"
          />
        </CompatFormItem>
        <CompatFormItem label="预计结束日期">
          <CompatDatePicker
            :model-value="createForm.expectedEndDate"
            type="date"
            value-format="YYYY-MM-DD"
            @update:model-value="(v) => { createForm.expectedEndDate = typeof v === 'string' ? v : undefined }"
          />
        </CompatFormItem>
        <CompatFormItem label="初始技能等级">
          <CompatInputNumber v-model="createForm.initialSkillLevel" :min="1" :max="10" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="createOpen = false">取消</CompatButton>
        <CompatButton type="primary" :loading="creating" @click="onCreate">创建</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import {
  CompatButton,
  CompatDatePicker,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInputNumber,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import {
  listTempWorkers,
  createTempWorker,
  updateTempWorker,
  type TempWorker,
} from '@/api/factoryConfigHub'
import { toDateString } from '@/utils/dateFormat'

const { notify, confirmBox } = usePlatformAFeedback()

interface Props {
  factoryId: string
}
const props = defineProps<Props>()

const loading = ref(false)
const creating = ref(false)
const rows = ref<TempWorker[]>([])
const createOpen = ref(false)
const createForm = reactive<{
  workerId?: number
  hireDate?: string
  expectedEndDate?: string
  initialSkillLevel?: number
}>({})

async function loadData() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await listTempWorkers(props.factoryId)
    if (res.success && res.data) rows.value = res.data
  } finally {
    loading.value = false
  }
}

function openCreate() {
  createForm.workerId = undefined
  createForm.hireDate = toDateString(new Date())
  createForm.expectedEndDate = undefined
  createForm.initialSkillLevel = 1
  createOpen.value = true
}

async function onCreate() {
  if (!createForm.workerId) {
    notify.warning('请填写员工 ID')
    return
  }
  if (!createForm.hireDate) {
    notify.warning('请选择入职日期')
    return
  }
  creating.value = true
  try {
    const res = await createTempWorker(props.factoryId, createForm)
    if (res.success) {
      notify.success('已新增临时工记录')
      createOpen.value = false
      await loadData()
    }
  } finally {
    creating.value = false
  }
}

async function onConvert(row: TempWorker) {
  await confirmBox(
    `确认将员工 ${row.workerId} 转为正式工?`,
    '转正确认',
    { type: 'warning' },
  ).catch((): null => null).then(async (confirmed: unknown): Promise<void> => {
    if (!confirmed) return
    if (!row.id) return
    try {
      const today = toDateString(new Date())
      await updateTempWorker(props.factoryId, row.id, {
        version: row.version,
        convertedToPermanent: true,
        conversionDate: today,
      })
      notify.success('已转正')
      await loadData()
    } catch (e: any) {
      const errorCode = e?.response?.data?.errorCode
      if (errorCode === 'VERSION_CONFLICT') {
        notify.warning('记录被他人修改, 刷新后重试')
        await loadData()
      }
    }
  })
}

onMounted(loadData)
</script>

<style scoped>
.temp-workers-panel {
  padding: 8px 0;
}
.toolbar {
  margin-bottom: 12px;
  display: flex;
  gap: 8px;
}
</style>
