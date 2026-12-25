<script setup lang="ts">
/**
 * 我参与的工作流 — Sprint 6 W1-B (C-MENU-PERSONAL-VIEW deferred sub 1).
 *
 * Round 12 §D X4 finding: HJ 工作流 6 sub-menu, Sprint 5 ship 1 (my-created),
 * 本视图填补 personal view 第 2 个 — 用户查看自己发起或作为 actor 处理过的所有 workflow
 * 实例（跨 status，后端按发起人或历史处理人去重）。
 *
 * 数据源: GET /api/mobile/{factoryId}/workflow/instances/my-participated
 *   - Backend shipped in Sprint 5 (commit 9105dbc70)
 *   - Repo: ApprovalWorkflowInstanceRepository.findParticipatedBy (DISTINCT JPQL join)
 *
 * 与 my-created.vue 差异:
 *   - my-created: 按 initiator 过滤 (我起的所有, 跨 status)
 *   - my-participated: 我发起或我处理过（含他人发起、由我处理的实例）
 *
 * @since 2026-05-19 (Sprint 6 W1-B)
 */
import { useWorkspaceListRefresh } from '@/composables/useWorkspaceListRefresh';
import { ref, computed } from 'vue';
import { enumLabel } from '@/utils/enumDisplay';
import { MODULE_LABELS } from './moduleLabels';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { get } from '@/api/request';
import {
  CompatButton,
  CompatPagination,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useToast } from '@nuxt/ui/composables/useToast';
import '@/components/compat/messages.css';
import { currentNodeText } from './nodeLabel';

const toast = useToast();

function notify(description: string, color: 'success' | 'error' | 'warning' | 'info' = 'info') {
  toast.add({
    description,
    color,
    duration: color === 'error' ? Infinity : 3000,
    progress: color !== 'error',
    close: color === 'error',
    class: ['compat-message-toast'],
  });
}

interface WorkflowInstanceRow {
  instanceId: string;
  moduleCode: string;
  /** 后端 DecisionTypeMetadataRegistry 下发的权威中文名; 渲染时优先用它。 */
  moduleLabel?: string;
  businessEntityId: string;
  businessSummary: string;
  currentNodeId: string | null;
  currentNodeLabel: string | null;
  // 后端 hydrateInstances 早就在填这个字段(节点 config 的 approverRoles),
  // 只是前端类型此前没声明 ⇒ currentNodeText() 靠它把英文节点名换成中文角色名。
  approverRoles?: string[] | null;
  initiatedAt: string | null;
  initiatedByUsername: string | null;
}

interface PageResp {
  content: WorkflowInstanceRow[];
  totalElements: number;
  totalPages: number;
  page: number;
  size: number;
}

const router = useRouter();
const authStore = useAuthStore();

const factoryId = computed(() => authStore.factoryId);
const instances = ref<WorkflowInstanceRow[]>([]);
const total = ref(0);
const loading = ref(false);
const currentPage = ref(1);
const pageSize = ref(20);

async function load(): Promise<void> {
  if (!factoryId.value) {
    notify('未登录或工厂 ID 缺失', 'warning');
    return;
  }
  loading.value = true;
  try {
    const resp = await get<PageResp>(
      `/${factoryId.value}/workflow/instances/my-participated`,
      { params: { page: currentPage.value, size: pageSize.value } },
    );
    if (resp.success && resp.data) {
      instances.value = resp.data.content || [];
      total.value = resp.data.totalElements ?? 0;
    } else {
      notify(resp.message || '加载我参与的工作流失败', 'error');
    }
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : '加载我参与的工作流失败';
    notify(msg, 'error');
    // eslint-disable-next-line no-console
    console.error('[MyParticipatedWorkflow] load failed:', msg);
  } finally {
    loading.value = false;
  }
}

function handlePageChange(page: number): void {
  currentPage.value = page;
  load();
}

function handleSizeChange(size: number): void {
  pageSize.value = size;
  currentPage.value = 1;
  load();
}

function goToDetail(row: WorkflowInstanceRow): void {
  if (row.moduleCode === 'PURCHASE_ORDER' && row.businessEntityId) {
    router.push(`/procurement/orders/${row.businessEntityId}`);
  } else if (row.moduleCode === 'SALES_ORDER' && row.businessEntityId) {
    router.push(`/sales/orders/${row.businessEntityId}`);
  } else {
    notify(`暂不支持跳转模块: ${row.moduleCode}`, 'info');
  }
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


useWorkspaceListRefresh(load);
</script>

<template>
  <div class="my-participated-workflow">
    <UCard>
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <h3>我参与的工作流</h3>
            <CompatTag size="small" type="info">{{ total }} 条记录</CompatTag>
          </div>
          <div class="header-right">
            <CompatButton type="primary" :loading="loading" @click="load">刷新</CompatButton>
          </div>
        </div>
      </template>

      <CompatTable
        :loading="loading"
        :data="instances"
        stripe
        empty-text="暂无您参与的工作流实例"
      >
        <CompatTableColumn label="业务摘要" min-width="280">
          <template #default="{ row }">
            <span class="biz-summary">{{ row.businessSummary }}</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="模块" width="120">
          <template #default="{ row }">
            <CompatTag size="small">{{ row.moduleLabel || enumLabel(row.moduleCode, MODULE_LABELS) }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="发起人" width="120">
          <template #default="{ row }">
            <span>{{ row.initiatedByUsername || '-' }}</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="当前节点" width="140">
          <template #default="{ row }">
            <!-- 缺陷 23 (2026-09-01, LIUSHANMEN 生产): 这里原来渲染裸的
                 `row.currentNodeLabel`, 而节点名在数据里**本来就是英文配置 key**
                 (后端 currentNodeLabel = node.getLabel()), 一线看到
                 `LIUSHANMEN admin approval` 判断不了卡在谁那里。
                 ⇒ 改用既有 helper: 英文名回退到授权角色中文名。
                 ⛔ 不新写第二份 —— `nodeLabel.ts` 是 PR #349 建的, 已有单测钉住,
                    6 个屏此前只有 pending.vue 接了它 (形态 B: 机制在、没接上)。 -->
            <CompatTag v-if="row.currentNodeLabel" size="small" type="warning">
              {{ currentNodeText(row) }}
            </CompatTag>
            <span v-else class="text-muted">已完成</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="发起时间" width="160">
          <template #default="{ row }">{{ formatTime(row.initiatedAt) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="100" fixed="right">
          <template #default="{ row }">
            <CompatButton type="primary" link @click="goToDetail(row)">查看</CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <div class="pagination-wrapper">
        <CompatPagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="handlePageChange"
          @size-change="handleSizeChange"
        />
      </div>
    </UCard>
  </div>
</template>

<style lang="scss" scoped>
.my-participated-workflow {
  padding: 16px;

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;

    .header-left {
      display: flex;
      align-items: center;
      gap: 12px;

      h3 {
        margin: 0;
        font-size: 16px;
        font-weight: 600;
      }
    }
  }

  .biz-summary {
    font-weight: 500;
    color: var(--cs-text);
  }

  .text-muted {
    color: var(--cs-muted);
    font-size: 13px;
  }

  .pagination-wrapper {
    margin-top: 16px;
    display: flex;
    justify-content: flex-end;
  }
}
</style>
