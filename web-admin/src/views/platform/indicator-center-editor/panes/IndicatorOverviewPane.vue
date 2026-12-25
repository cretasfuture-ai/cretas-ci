<!--
  IndicatorOverviewPane — Tab 1: 基本信息 + CRUD (PATCH semantics)。

  显示 + 编辑指标的基础字段, 含停用按钮 + 触发立即重算。
-->
<template>
  <div class="pane">
    <CompatDescriptions :column="2" border>
      <CompatDescriptionsItem label="编码">
        <code>{{ detail.code }}</code>
      </CompatDescriptionsItem>
      <CompatDescriptionsItem label="名称">{{ detail.name }}</CompatDescriptionsItem>
      <CompatDescriptionsItem label="分类">
        <CompatTag>{{ INDICATOR_CATEGORY_LABELS[detail.category] }}</CompatTag>
      </CompatDescriptionsItem>
      <CompatDescriptionsItem label="单位">{{ detail.unit || '—' }}</CompatDescriptionsItem>
      <CompatDescriptionsItem label="计算策略">
        {{ COMPUTE_STRATEGY_LABELS[detail.computeStrategy] }}
      </CompatDescriptionsItem>
      <CompatDescriptionsItem label="缓存 TTL">
        {{ detail.cacheTtlSeconds || 0 }} 秒
      </CompatDescriptionsItem>
      <CompatDescriptionsItem label="状态">
        <CompatTag :type="detail.isActive ? 'success' : 'info'">
          {{ detail.isActive ? '启用' : '已停用' }}
        </CompatTag>
      </CompatDescriptionsItem>
      <CompatDescriptionsItem label="显示顺序">{{ detail.displayOrder ?? '—' }}</CompatDescriptionsItem>
      <CompatDescriptionsItem label="最新值" :span="2">
        <strong style="color: var(--el-color-primary)">
          {{ detail.lastValue ?? '—' }} {{ detail.unit || '' }}
        </strong>
        <span class="ts" v-if="detail.lastComputedAt">
          ({{ formatTs(detail.lastComputedAt) }})
        </span>
      </CompatDescriptionsItem>
      <CompatDescriptionsItem label="描述" :span="2">
        <span class="desc">{{ detail.description || '—' }}</span>
      </CompatDescriptionsItem>
    </CompatDescriptions>

    <div class="actions">
      <CompatButton @click="onEditClick" icon="i-lucide-pencil">编辑</CompatButton>
      <CompatButton type="primary" @click="onRecompute" icon="i-lucide-refresh-cw" :loading="recomputing">
        立即重算
      </CompatButton>
      <CompatButton
        type="danger"
        icon="i-lucide-trash-2"
        :disabled="!detail.isActive"
        @click="onDeactivateClick"
      >
        停用
      </CompatButton>
    </div>

    <!-- Edit dialog -->
    <CompatDialog v-model="editVisible" :title="`编辑指标: ${detail.name}`" width="600px">
      <CompatForm :model="editForm" label-width="100px">
        <CompatFormItem label="名称" prop="name" required>
          <CompatInput v-model="editForm.name" maxlength="200" />
        </CompatFormItem>
        <CompatFormItem label="分类">
          <CompatSelect v-model="editForm.category" style="width: 100%">
            <CompatOption
              v-for="c in INDICATOR_CATEGORIES"
              :key="c"
              :label="INDICATOR_CATEGORY_LABELS[c]"
              :value="c"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="单位">
          <CompatInput v-model="editForm.unit" maxlength="30" />
        </CompatFormItem>
        <CompatFormItem label="计算策略">
          <CompatRadioGroup v-model="editForm.computeStrategy">
            <CompatRadio value="REALTIME">{{ COMPUTE_STRATEGY_LABELS.REALTIME }}</CompatRadio>
            <CompatRadio value="CACHED">{{ COMPUTE_STRATEGY_LABELS.CACHED }}</CompatRadio>
            <CompatRadio value="PRECOMPUTED">{{ COMPUTE_STRATEGY_LABELS.PRECOMPUTED }}</CompatRadio>
          </CompatRadioGroup>
        </CompatFormItem>
        <CompatFormItem label="缓存 TTL (秒)">
          <CompatInputNumber v-model="editForm.cacheTtlSeconds" :min="0" :step="60" />
        </CompatFormItem>
        <CompatFormItem label="显示顺序">
          <CompatInputNumber v-model="editForm.displayOrder" :min="0" :step="10" />
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="editForm.description" type="textarea" :rows="3" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="editVisible = false">取消</CompatButton>
        <CompatButton type="primary" @click="onSave" :loading="saving">保存</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import {
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatRadio,
  CompatRadioGroup,
  CompatSelect,
  CompatTag,
} from '@/components/compat'
import { usePlatformBFeedback } from '@/views/platform/platformBFeedback'
import {
  indicatorsApi,
  type IndicatorCategory,
  type IndicatorDetail,
  type ComputeStrategy,
  INDICATOR_CATEGORIES,
  INDICATOR_CATEGORY_LABELS,
  COMPUTE_STRATEGY_LABELS,
} from '@/api/canvasIndicators'

interface Props {
  factoryId: string
  detail: IndicatorDetail
}
const props = defineProps<Props>()
const { notify, confirmBox } = usePlatformBFeedback()
const emit = defineEmits<{
  (e: 'updated'): void
  (e: 'deactivated'): void
}>()

const editVisible = ref(false)
const saving = ref(false)
const recomputing = ref(false)
const editForm = ref({
  name: '',
  category: 'FACTORY' as IndicatorCategory,
  unit: '',
  computeStrategy: 'CACHED' as ComputeStrategy,
  cacheTtlSeconds: 3600,
  displayOrder: 0,
  description: '',
})

function onEditClick() {
  editForm.value.name = props.detail.name
  editForm.value.category = props.detail.category
  editForm.value.unit = props.detail.unit ?? ''
  editForm.value.computeStrategy = props.detail.computeStrategy
  editForm.value.cacheTtlSeconds = props.detail.cacheTtlSeconds ?? 3600
  editForm.value.displayOrder = props.detail.displayOrder ?? 0
  editForm.value.description = props.detail.description ?? ''
  editVisible.value = true
}

async function onSave() {
  if (!editForm.value.name?.trim()) {
    notify.warning('请填写名称')
    return
  }
  saving.value = true
  try {
    await indicatorsApi.update(props.factoryId, props.detail.id, {
      name: editForm.value.name.trim(),
      category: editForm.value.category,
      unit: editForm.value.unit?.trim() || undefined,
      computeStrategy: editForm.value.computeStrategy,
      cacheTtlSeconds: editForm.value.cacheTtlSeconds,
      displayOrder: editForm.value.displayOrder,
      description: editForm.value.description?.trim() || undefined,
    })
    editVisible.value = false
    emit('updated')
  } catch (err) {
    console.error('save failed', err)
  } finally {
    saving.value = false
  }
}

async function onRecompute() {
  recomputing.value = true
  try {
    const resp = await indicatorsApi.recompute(props.factoryId, props.detail.id)
    const payload = resp.data
    notify.success(
      `重算完成 value=${payload?.value ?? '—'}${payload?.note ? ` (${payload.note})` : ''}`,
    )
    emit('updated')
  } catch (err) {
    console.error('recompute failed', err)
  } finally {
    recomputing.value = false
  }
}

async function onDeactivateClick() {
  try {
    await confirmBox(`确认停用指标 ${props.detail.name}? 历史 snapshot 不会删除。`)
  } catch {
    return
  }
  await onDeactivate()
}

async function onDeactivate() {
  try {
    await indicatorsApi.deactivate(props.factoryId, props.detail.id)
    emit('deactivated')
  } catch (err) {
    console.error('deactivate failed', err)
  }
}

function formatTs(ts: string): string {
  try {
    return new Date(ts).toLocaleString('zh-CN', { hour12: false })
  } catch {
    return ts
  }
}
</script>

<style scoped>
.pane {
  padding: 8px 0;
}

.actions {
  margin-top: 16px;
  display: flex;
  gap: 8px;
}

.ts {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.desc {
  white-space: pre-wrap;
  color: var(--el-text-color-regular);
}
</style>
