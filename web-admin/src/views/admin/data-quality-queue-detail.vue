<!--
  数据质量队列详情页 — 餐饮 Phase A A-3 (Task 3.6).

  URL: /system/data-quality-queue/:id
  Roles: factory_super_admin | platform_admin | permission_admin
  Hidden: true (reached from list page via router-link or browser back)

  Shows:
  - el-page-header with breadcrumb back to /system/data-quality-queue
  - el-card: current item summary (first row = most recent)
  - el-table: full history for same (factoryId, entityType, rawName)

  No `as any` — all types from @/api/admin/data-quality-queue.
-->
<script setup lang="ts">
import {
  CompatAlert,
  CompatBreadcrumb,
  CompatBreadcrumbItem,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatEmpty,
  CompatPageHeader,
  CompatSkeleton,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  CompatText,
} from '@/components/compat';
import { ref, computed, onMounted } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import { useFinanceFeedback } from '@/views/finance/financeFeedback';
import {
  fetchQueueHistory,
  type HistoryItem,
} from '@/api/admin/data-quality-queue';

// ── Router ─────────────────────────────────────────────────────────────────

const route = useRoute();
const router = useRouter();
const { notify } = useFinanceFeedback();

const itemId = computed<number>(() => {
  const raw = route.params.id;
  const n = parseInt(Array.isArray(raw) ? raw[0] : raw, 10);
  return isNaN(n) ? 0 : n;
});

function goBack(): void {
  router.push('/system/data-quality-queue');
}

// ── State ──────────────────────────────────────────────────────────────────

const loading = ref<boolean>(false);
const loadError = ref<string | null>(null);
const historyItems = ref<HistoryItem[]>([]);

// Match the URL ID exactly. The "DESC-ordered list" assumption fails when
// multiple rows share the same created_at (PG returns them in undefined order)
// — found in real-window verify where /detail/117 was showing row 115's data
// because items[0] happened to be the lowest-id row, not the URL's id.
const currentItem = computed<HistoryItem | null>(
  () =>
    historyItems.value.find((it) => it.id === itemId.value) ??
    historyItems.value[0] ??
    null
);

// ── Data loading ───────────────────────────────────────────────────────────

async function load(): Promise<void> {
  if (!itemId.value) {
    loadError.value = '无效的队列项 ID';
    return;
  }
  loading.value = true;
  loadError.value = null;
  try {
    const resp = await fetchQueueHistory(itemId.value);
    historyItems.value = resp.items;
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    loadError.value = msg;
    notify.error(`加载历史失败: ${msg}`);
  } finally {
    loading.value = false;
  }
}

// ── Helpers ────────────────────────────────────────────────────────────────

function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    return new Intl.DateTimeFormat('zh-CN', {
      year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit',
      hour12: false,
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function statusTagType(status: string): 'warning' | 'success' | 'danger' | 'info' {
  switch (status) {
    case 'PENDING': return 'warning';
    case 'CONFIRMED': return 'success';
    case 'REJECTED': return 'danger';
    case 'DEFERRED': return 'info';
    default: return 'info';
  }
}

function statusLabel(status: string): string {
  switch (status) {
    case 'PENDING': return '待处理';
    case 'CONFIRMED': return '已确认';
    case 'REJECTED': return '已拒绝';
    case 'DEFERRED': return '已推迟';
    default: return status;
  }
}

function priorityTagType(priority: string): 'danger' | 'warning' | 'info' {
  switch (priority) {
    case 'HIGH': return 'danger';
    case 'MEDIUM': return 'warning';
    default: return 'info';
  }
}

function confidencePercent(c: number | null): string {
  if (c == null) return '—';
  return `${Math.round(c * 100)}%`;
}

// P4a (Task 8): for a dish (菜名归一) item, surface the proposed member dish
// names from the row's extra JSONB (member_names) so the detail view shows what
// would be merged. The history endpoint returns extra as-is; no extra API call.
const isDishItem = computed<boolean>(
  () => currentItem.value?.entityType === 'dish'
);

const dishMemberNames = computed<string[]>(() => {
  const extra = currentItem.value?.extra;
  if (!extra || typeof extra !== 'object') return [];
  const raw = (extra as Record<string, unknown>).member_names;
  if (!Array.isArray(raw)) return [];
  return raw.map((x) => String(x));
});

const dishProposalKind = computed<string>(() => {
  const extra = currentItem.value?.extra;
  if (!extra || typeof extra !== 'object') return '';
  const raw = (extra as Record<string, unknown>).proposal_kind;
  return raw == null ? '' : String(raw);
});

// ── Lifecycle ──────────────────────────────────────────────────────────────

onMounted(load);
</script>

<template>
  <div class="dq-detail-page">

    <!-- Page header / breadcrumb -->
    <CompatPageHeader @back="goBack" style="margin-bottom: 16px;">
      <template #content>
        <span>数据质量队列详情</span>
        <CompatText type="info" size="small" style="margin-left: 8px;">
          (ID: {{ itemId }})
        </CompatText>
      </template>
      <template #breadcrumb>
        <CompatBreadcrumb separator="/">
          <CompatBreadcrumbItem :to="{ path: '/system/data-quality-queue' }">
            数据质量队列
          </CompatBreadcrumbItem>
          <CompatBreadcrumbItem>详情</CompatBreadcrumbItem>
        </CompatBreadcrumb>
      </template>
    </CompatPageHeader>

    <!-- Loading skeleton -->
    <CompatSkeleton v-if="loading" :rows="8" animated />

    <!-- Error state -->
    <CompatAlert
      v-else-if="loadError"
      type="error"
      :title="`加载失败: ${loadError}`"
      show-icon
      :closable="false"
    />

    <!-- Empty -->
    <CompatEmpty
      v-else-if="historyItems.length === 0"
      description="未找到该队列项的历史记录"
    />

    <template v-else>

      <!-- Current item card -->
      <UCard style="margin-bottom: 16px;">
        <template #header>
          <div class="card-header">
            <span>当前状态</span>
            <CompatTag
              v-if="currentItem"
              :type="statusTagType(currentItem.status)"
              size="small"
            >
              {{ statusLabel(currentItem.status) }}
            </CompatTag>
          </div>
        </template>

        <CompatDescriptions
          v-if="currentItem"
          :column="2"
          border
          size="small"
        >
          <CompatDescriptionsItem label="原始名称">
            {{ currentItem.rawName || '—' }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="实体类型">
            {{ currentItem.entityType || '—' }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="优先级">
            <CompatTag :type="priorityTagType(currentItem.priority)" size="small">
              {{ currentItem.priority || '—' }}
            </CompatTag>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="置信度">
            {{ confidencePercent(currentItem.confidence) }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="候选实体 ID">
            {{ currentItem.candidateEntityId ?? '—' }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="已解析至实体 ID">
            {{ currentItem.resolvedToEntityId ?? '—' }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="AI 决策">
            {{ currentItem.decidedByAgent || '—' }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="处理动作">
            {{ currentItem.adminAction || '—' }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="处理人">
            {{ currentItem.adminUser || '—' }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="处理时间">
            {{ formatDateTime(currentItem.adminAt) }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="创建时间">
            {{ formatDateTime(currentItem.createdAt) }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="推理说明" :span="2">
            <span class="reasoning-text">{{ currentItem.reasoning || '—' }}</span>
          </CompatDescriptionsItem>
        </CompatDescriptions>
      </UCard>

      <!-- P4a (Task 8): dish proposal member dishes (菜名归一 detail) -->
      <UCard v-if="isDishItem" style="margin-bottom: 16px;">
        <template #header>
          <span>归一成员菜名（{{ dishProposalKind || '提议' }}，共 {{ dishMemberNames.length }} 个）</span>
        </template>
        <CompatEmpty
          v-if="dishMemberNames.length === 0"
          description="该提议无成员菜名记录"
        />
        <div v-else class="dish-member-tags">
          <CompatTag
            v-for="(name, idx) in dishMemberNames"
            :key="idx"
            size="default"
            type="info"
            class="dish-member-tag"
          >{{ name }}</CompatTag>
        </div>
        <p class="dish-member-note">
          字面相似不等于同菜（如 青花椒鱼 ≠ 青花椒虾）。确认归一将合并这些名字的销量/营收/评价统计。
        </p>
      </UCard>

      <!-- History table card -->
      <UCard>
        <template #header>
          <span>历史记录（同原始名称，共 {{ historyItems.length }} 条）</span>
        </template>

        <CompatTable
          :data="historyItems"
          stripe
          size="default"
          class="history-table"
        >
          <CompatTableColumn label="ID" prop="id" width="80" />

          <CompatTableColumn label="状态" width="100">
            <template #default="{ row }">
              <CompatTag :type="statusTagType(row.status)" size="small">
                {{ statusLabel(row.status) }}
              </CompatTag>
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="优先级" width="90">
            <template #default="{ row }">
              <CompatTag :type="priorityTagType(row.priority)" size="small">
                {{ row.priority || '—' }}
              </CompatTag>
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="置信度" width="90">
            <template #default="{ row }">
              {{ confidencePercent(row.confidence) }}
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="候选实体 ID" prop="candidateEntityId" width="110">
            <template #default="{ row }">
              {{ row.candidateEntityId ?? '—' }}
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="已解析至" prop="resolvedToEntityId" width="100">
            <template #default="{ row }">
              {{ row.resolvedToEntityId ?? '—' }}
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="处理动作" prop="adminAction" width="120">
            <template #default="{ row }">
              {{ row.adminAction || '—' }}
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="处理人" prop="adminUser" width="120">
            <template #default="{ row }">
              {{ row.adminUser || '—' }}
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="处理时间" width="160">
            <template #default="{ row }">
              {{ formatDateTime(row.adminAt) }}
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="创建时间" width="160">
            <template #default="{ row }">
              {{ formatDateTime(row.createdAt) }}
            </template>
          </CompatTableColumn>

          <CompatTableColumn label="推理说明" min-width="200">
            <template #default="{ row }">
              <span class="reasoning-text">{{ row.reasoning || '—' }}</span>
            </template>
          </CompatTableColumn>
        </CompatTable>
      </UCard>

    </template>
  </div>
</template>

<style scoped>
.dq-detail-page {
  padding: 16px;
}

.card-header {
  display: flex;
  align-items: center;
  gap: 8px;
}

.history-table {
  width: 100%;
}

.reasoning-text {
  font-size: 13px;
  color: #606266;
  word-break: break-all;
}

/* P4a (Task 8) — dish member tags in detail */
.dish-member-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.dish-member-tag {
  margin-bottom: 4px;
}

.dish-member-note {
  margin-top: 12px;
  font-size: 12px;
  color: #e6a23c;
}
</style>
