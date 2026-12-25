<!-- SchedulerPanel.vue — Canvas Editor 第7个 Tab: 定时任务配置 (Round 4 Fix P1-10) -->
<template>
  <div class="scheduler-panel">
    <div class="panel-header">
      <h3>定时任务配置</h3>
      <CompatButton type="primary" size="small" @click="showCreateDialog = true">
        新建定时任务
      </CompatButton>
    </div>

    <CompatTable :data="schedulerConfigs" :loading="loading" empty-text="暂无定时任务">
      <CompatTableColumn prop="taskCode" label="任务代码" width="200" />
      <CompatTableColumn prop="description" label="描述" />
      <CompatTableColumn prop="cronExpression" label="Cron 表达式" width="180">
        <template #default="{ row }">
          <code class="cron-expr">{{ row.cronExpression }}</code>
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="toolOrMethod" label="执行工具" width="200" />
      <CompatTableColumn label="状态" width="80">
        <template #default="{ row }">
          <CompatSwitch v-model="row.enabled" @change="toggleEnabled(row)" size="small" />
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="操作" width="170">
        <template #default="{ row }">
          <CompatButton type="primary" link size="small" @click="editConfig(row)">编辑</CompatButton>
          <CompatButton type="primary" link size="small" @click="openHistory(row)">运行记录</CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <SchedulerRunHistory v-model="showHistory" :factory-id="props.factoryId" :task-code="historyTaskCode" />

    <!-- Create/Edit Dialog -->
    <CompatDialog v-model="showCreateDialog" :title="editMode ? '编辑定时任务' : '新建定时任务'" width="600px">
      <CompatForm :model="form" label-width="100px">
        <CompatFormItem label="任务代码" required>
          <CompatInput v-model="form.taskCode" :disabled="editMode" placeholder="如: BATCH_EXPIRE_SCAN" />
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="form.description" placeholder="任务用途说明" />
        </CompatFormItem>
        <CompatFormItem label="Cron 表达式" required>
          <CompatInput v-model="form.cronExpression" placeholder="如: 0 */30 * * * ? 每30分钟" />
          <div class="cron-hint">格式: 秒 分 时 日 月 周 (年)</div>
        </CompatFormItem>
        <CompatFormItem label="执行工具">
          <CompatInput v-model="form.toolOrMethod" placeholder="工具名称, 如: batch_expire_scan" />
        </CompatFormItem>
        <CompatFormItem label="参数 (JSON)">
          <CompatInput v-model="form.paramsJson" type="textarea" :rows="3" placeholder='{"key": "value"}' />
        </CompatFormItem>
        <CompatFormItem label="启用">
          <CompatSwitch v-model="form.enabled" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="showCreateDialog = false">取消</CompatButton>
        <CompatButton type="primary" @click="saveConfig">保存</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { CompatButton, CompatDialog, CompatForm, CompatFormItem, CompatInput, CompatSwitch, CompatTable, CompatTableColumn } from '@/components/compat'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'
import { getSchedulerConfigs, setSchedulerConfig } from '@/api/canvasApi'
import type { SchedulerConfig } from '@/types/canvas'
import SchedulerRunHistory from './SchedulerRunHistory.vue'

const { notify } = usePlatformAFeedback()

const props = defineProps<{ factoryId: string }>()

const schedulerConfigs = ref<SchedulerConfig[]>([])
const loading = ref(false)
const showCreateDialog = ref(false)
const showHistory = ref(false)
const historyTaskCode = ref('')

function openHistory(config: SchedulerConfig) {
  historyTaskCode.value = config.taskCode
  showHistory.value = true
}
const editMode = ref(false)

const form = ref({
  taskCode: '',
  description: '',
  cronExpression: '0 0 2 * * ?',
  toolOrMethod: '',
  paramsJson: '{}',
  enabled: true,
})

async function loadConfigs() {
  if (!props.factoryId) return
  loading.value = true
  try {
    const res = await getSchedulerConfigs(props.factoryId)
    schedulerConfigs.value = res.data || []
  } catch (e: any) {
    notify.error('加载定时任务失败: ' + (e?.message || 'unknown'))
  } finally {
    loading.value = false
  }
}

function editConfig(config: SchedulerConfig) {
  editMode.value = true
  form.value = {
    taskCode: config.taskCode,
    description: config.description || '',
    cronExpression: config.cronExpression,
    toolOrMethod: config.toolOrMethod || '',
    paramsJson: JSON.stringify(config.params || {}, null, 2),
    enabled: config.enabled,
  }
  showCreateDialog.value = true
}

async function saveConfig() {
  try {
    const params = JSON.parse(form.value.paramsJson || '{}')
    await setSchedulerConfig(props.factoryId, form.value.taskCode, {
      description: form.value.description,
      cronExpression: form.value.cronExpression,
      toolOrMethod: form.value.toolOrMethod,
      params,
      enabled: form.value.enabled,
    })
    notify.success(editMode.value ? '更新成功' : '创建成功')
    showCreateDialog.value = false
    editMode.value = false
    await loadConfigs()
  } catch (e: any) {
    notify.error('保存失败: ' + (e?.message || 'unknown'))
  }
}

async function toggleEnabled(config: SchedulerConfig) {
  try {
    await setSchedulerConfig(props.factoryId, config.taskCode, { enabled: config.enabled })
    notify.success(`${config.taskCode} 已${config.enabled ? '启用' : '禁用'}`)
  } catch (e: any) {
    notify.error('切换失败')
    config.enabled = !config.enabled
  }
}

onMounted(loadConfigs)
</script>

<style scoped>
.scheduler-panel { padding: 16px; }
.panel-header {
  display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px;
}
.panel-header h3 { margin: 0; font-size: 16px; }
.cron-expr {
  font-family: 'Courier New', monospace;
  background: var(--el-fill-color-light);
  padding: 2px 6px;
  border-radius: 3px;
  font-size: 12px;
}
.cron-hint { font-size: 11px; color: var(--el-text-color-placeholder); margin-top: 4px; }
</style>
