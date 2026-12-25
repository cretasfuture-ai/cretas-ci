<!--
  BatchLineagePane — Tab 8: 批次溯源 (lineage closure)。

  给定 batchType + batchId, 用 closure 表查询 全部祖先 + 后代 (含跳数 depth)。
  关键能力 — vs GuanData V8.2 差异化护城河 (食品行业 forensic 追溯)。
-->
<template>
  <div class="pane">
    <CompatAlert
      type="success"
      :closable="false"
      title="批次溯源 — 食品行业核心能力"
      description="任意批次正向 / 反向追溯, 含跳数 depth + 流转数量。客户投诉追责必需。"
      show-icon
      style="margin-bottom: 12px"
    />

    <CompatForm :inline="true" :model="form" label-width="100px">
      <CompatFormItem label="批次类型">
        <CompatSelect v-model="form.batchType" style="width: 200px">
          <CompatOption label="原料批次 (MATERIAL_BATCH)" value="MATERIAL_BATCH" />
          <CompatOption label="生产批次 (PRODUCTION_BATCH)" value="PRODUCTION_BATCH" />
          <CompatOption label="成品批次 (FINISHED_BATCH)" value="FINISHED_BATCH" />
          <CompatOption label="出货 (SHIPMENT_RECORD)" value="SHIPMENT_RECORD" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem label="批次 ID">
        <CompatInput v-model="form.batchId" placeholder="输入批次 ID" style="width: 280px" />
      </CompatFormItem>
      <CompatFormItem label="最大跳数">
        <!-- 上限 50 = 后端 LineageGraphAssembler.MAX_DEPTH_CAP; 每道工序占 2 跳 -->
        <CompatInputNumber v-model="form.maxDepth" :min="1" :max="50" />
      </CompatFormItem>
      <CompatFormItem>
        <CompatButton type="primary" icon="i-lucide-search" :loading="loading" @click="onQuery">
          溯源
        </CompatButton>
      </CompatFormItem>
    </CompatForm>

    <CompatEmpty v-if="!result && !loading" description="请输入批次 ID 并点击溯源" />

    <template v-if="result">
      <UCard class="summary-card">
        <template #header>
          <strong>批次 {{ result.batchId }}</strong>
          <CompatTag size="small" style="margin-left: 8px">{{ result.batchType }}</CompatTag>
          <span class="muted" style="margin-left: 12px">
            上游 {{ result.ancestors.length }} / 下游 {{ result.descendants.length }} / 关联边 {{ result.edges.length }}
          </span>
        </template>
      </UCard>

      <CompatRow :gutter="12" style="margin-top: 12px">
        <CompatCol :span="12">
          <UCard>
            <template #header><strong>上游 (Ancestors — 此批次的原料 / 前置批次)</strong></template>
            <CompatEmpty v-if="result.ancestors.length === 0" description="无上游" :image-size="40" />
            <CompatTable v-else :data="result.ancestors" border max-height="320">
              <CompatTableColumn prop="ancestorType" label="类型" width="160" />
              <CompatTableColumn prop="ancestorId" label="ID" show-overflow-tooltip />
              <CompatTableColumn prop="depth" label="跳数" width="80">
                <template #default="{ row }">
                  <CompatTag size="small">depth {{ row.depth }}</CompatTag>
                </template>
              </CompatTableColumn>
            </CompatTable>
          </UCard>
        </CompatCol>
        <CompatCol :span="12">
          <UCard>
            <template #header><strong>下游 (Descendants — 由此批次衍生的批次)</strong></template>
            <CompatEmpty v-if="result.descendants.length === 0" description="无下游" :image-size="40" />
            <CompatTable v-else :data="result.descendants" border max-height="320">
              <CompatTableColumn prop="descendantType" label="类型" width="160" />
              <CompatTableColumn prop="descendantId" label="ID" show-overflow-tooltip />
              <CompatTableColumn prop="depth" label="跳数" width="80">
                <template #default="{ row }">
                  <CompatTag size="small">depth {{ row.depth }}</CompatTag>
                </template>
              </CompatTableColumn>
            </CompatTable>
          </UCard>
        </CompatCol>
      </CompatRow>

      <UCard v-if="result.edges.length > 0" style="margin-top: 12px">
        <template #header><strong>直接关联边 (raw {@code batch_lineage_edges})</strong></template>
        <CompatTable :data="result.edges" border max-height="320">
          <CompatTableColumn prop="edgeType" label="边类型" width="180" />
          <CompatTableColumn label="源 → 目标" min-width="320">
            <template #default="{ row }">
              <code>{{ row.sourceType }}/{{ row.sourceId }}</code>
              <span class="arrow"> → </span>
              <code>{{ row.targetType }}/{{ row.targetId }}</code>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="quantityUsed" label="使用数量" width="140">
            <template #default="{ row }">
              {{ row.quantityUsed ?? '—' }}
              <span class="muted">{{ row.unit ?? '' }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="eventTime" label="业务时刻" width="160">
            <template #default="{ row }">
              {{ row.eventTime ? formatTs(row.eventTime) : '—' }}
            </template>
          </CompatTableColumn>
        </CompatTable>
      </UCard>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import {
  CompatAlert,
  CompatButton,
  CompatCol,
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatRow,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat'
import { usePlatformBFeedback } from '@/views/platform/platformBFeedback'
import { indicatorsApi, type BatchLineageGraph } from '@/api/canvasIndicators'

interface Props {
  factoryId: string
}
const props = defineProps<Props>()
const { notify } = usePlatformBFeedback()

const form = ref({
  batchType: 'PRODUCTION_BATCH',
  batchId: '',
  // 缺省取整条链 (= 后端上限 50); 原来的 5 只看得到最后两道工序
  maxDepth: 50,
})
const result = ref<BatchLineageGraph | null>(null)
const loading = ref(false)

async function onQuery() {
  if (!form.value.batchId?.trim()) {
    notify.warning('请输入批次 ID')
    return
  }
  loading.value = true
  try {
    const resp = await indicatorsApi.batchLineage(
      props.factoryId,
      form.value.batchType,
      form.value.batchId.trim(),
      form.value.maxDepth,
    )
    result.value = (resp.data ?? null) as BatchLineageGraph | null
  } catch (err) {
    console.error('batch lineage failed', err)
    result.value = null
  } finally {
    loading.value = false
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

.summary-card {
  background: var(--el-fill-color-lighter);
}

.muted {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.arrow {
  margin: 0 6px;
  color: var(--el-color-primary);
  font-weight: bold;
}
</style>
