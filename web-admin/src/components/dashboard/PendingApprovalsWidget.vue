<script setup lang="ts">
/**
 * 我待审 widget — issue #20 (Phase 1 final closure for ADR-001 AC-3).
 *
 * 展示当前登录用户角色的待审 RUNNING workflow 实例.
 * - finance_manager → 看含财务审批节点的 PO
 * - quality_manager → 看含质检审批节点的 PO
 * - factory_super_admin → 看全部 (兜底)
 *
 * 数据源: GET /api/mobile/{factoryId}/workflow/instances/pending
 * 点击行: PURCHASE_ORDER → 跳 /procurement/orders/{businessEntityId}
 */
import { ref, onMounted, computed } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { get } from '@/api/request';
import { useT } from '@/i18n-pilot/useT';
import { approvalNodeLabel } from '@/utils/enumDisplay';
import {
  CompatAlert, CompatBadge, CompatButton,
  CompatTable, CompatTableColumn, CompatTag,
} from '@/components/compat';

interface PendingInstance {
  instanceId: string;
  moduleCode: string;
  businessEntityId: string;
  businessSummary: string;
  currentNodeId: string | null;
  currentNodeLabel: string | null;
  initiatedAt: string | null;
  initiatedByUsername: string | null;
}

interface PendingPageResp {
  content: PendingInstance[];
  totalElements: number;
  totalPages: number;
  page: number;
  size: number;
}

const { t } = useT();
const router = useRouter();
const authStore = useAuthStore();

const factoryId = computed(() => authStore.factoryId);
const instances = ref<PendingInstance[]>([]);
const total = ref(0);
const loading = ref(false);
const loadError = ref<string | null>(null);

// 仅显示 widget 当 totalElements > 0 (避免给无待审的角色空 card)
const visible = computed(() => total.value > 0);

async function load(): Promise<void> {
  if (!factoryId.value || authStore.isPlatform) return;
  loading.value = true;
  loadError.value = null;
  try {
    const resp = await get<PendingPageResp>(
      `/${factoryId.value}/workflow/instances/pending`,
      { params: { page: 1, size: 20 } }
    );
    if (resp.success && resp.data) {
      instances.value = resp.data.content || [];
      total.value = resp.data.totalElements ?? instances.value.length;
    } else {
      loadError.value = resp.message || '';
    }
  } catch (e: unknown) {
    // 静默失败 — widget 不应阻断 Dashboard 渲染
    const msg = e instanceof Error ? e.message : '';
    loadError.value = msg;
    // eslint-disable-next-line no-console
    console.warn('[PendingApprovalsWidget] load failed:', msg);
  } finally {
    loading.value = false;
  }
}

function goToDetail(row: PendingInstance): void {
  // 审批动作统一在 OA 中完成；业务详情只读展示状态与轨迹。
  router.push({ path: '/workflow/pending', query: { instanceId: row.instanceId } });
}

function formatTime(iso: string | null): string {
  if (!iso) return '-';
  try {
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  } catch {
    return iso;
  }
}

onMounted(() => {
  load();
});
</script>

<template>
  <UCard v-if="visible" class="pending-approvals-widget" v-loading="loading">
    <template #header>
      <div class="widget-header">
        <span class="title">
 <span class="icon"></span>
          {{ t('common.pendingApprovals.title') }}
          <CompatBadge :value="total" class="count-badge" type="danger" />
        </span>
        <CompatButton type="primary" link @click="load" :loading="loading">{{ t('common.pendingApprovals.refresh') }}</CompatButton>
      </div>
    </template>

    <CompatAlert
      v-if="loadError !== null"
      :title="loadError || t('common.pendingApprovals.loadFailed')"
      type="warning"
      show-icon
      :closable="false"
      style="margin-bottom: 12px"
    />

    <CompatTable
      :data="instances"
      stripe
      size="small"
      style="width: 100%"
      :empty-text="t('common.pendingApprovals.empty')"
      @row-click="goToDetail"
    >
      <CompatTableColumn prop="businessSummary" :label="t('common.pendingApprovals.item')" min-width="280">
        <template #default="{ row }">
          <span class="biz-summary">{{ row.businessSummary }}</span>
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="currentNodeLabel" :label="t('common.pendingApprovals.step')" width="200">
        <template #default="{ row }">
          <!-- 节点文字来自后端流程配置；空或角色码（如 quality_manager）按界面语言显示，不露英文码。超出列宽省略，悬停看全文 -->
          <CompatTag class="node-tag" size="small" type="warning" data-testid="approval-node-label"
            :title="approvalNodeLabel(row.currentNodeLabel, row.currentNodeId)">{{ approvalNodeLabel(row.currentNodeLabel, row.currentNodeId) }}</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="initiatedByUsername" :label="t('common.userDisplay.initiator')" width="140">
        <template #default="{ row }">{{ row.initiatedByUsername || t('common.pendingApprovals.system') }}</template>
      </CompatTableColumn>
      <CompatTableColumn prop="initiatedAt" :label="t('common.pendingApprovals.startedAt')" width="160">
        <template #default="{ row }">{{ formatTime(row.initiatedAt) }}</template>
      </CompatTableColumn>
      <CompatTableColumn :label="t('common.pendingApprovals.actions')" width="100" fixed="right">
        <template #default="{ row }">
          <CompatButton type="primary" link @click.stop="goToDetail(row)">{{ t('common.pendingApprovals.view') }}</CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>
  </UCard>
</template>

<style lang="scss" scoped>
.pending-approvals-widget {
  margin-bottom: 16px;

  .widget-header {
    display: flex;
    justify-content: space-between;
    align-items: center;

    .title {
      display: flex;
      align-items: center;
      gap: 8px;
      font-weight: 600;
      font-size: 16px;

      .icon {
        font-size: 18px;
      }

      .count-badge {
        margin-left: 4px;
      }
    }
  }

  :deep(.cs-table) {
    cursor: pointer;
  }

  .node-tag {
    display: inline-block;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .biz-summary {
    font-weight: 500;
    color: #303133;
  }
}
</style>
