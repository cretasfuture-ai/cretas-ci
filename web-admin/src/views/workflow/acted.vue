<script setup lang="ts">
import { useWorkspaceListRefresh } from '@/composables/useWorkspaceListRefresh';
import ListEmptyExplain from '@/components/common/ListEmptyExplain.vue';
/** Personal OA "已处理": only instances on which the current user acted. */
import { ref, computed } from 'vue';
import { enumLabel } from '@/utils/enumDisplay';
import { MODULE_LABELS } from './moduleLabels';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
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
import OrderPeekDrawer from '@/views/finance/components/OrderPeekDrawer.vue';
import { isRouteReachable, PEEKABLE_BY_MODULE } from './approvalDocReach';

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
const permissionStore = usePermissionStore();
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
      `/${factoryId.value}/workflow/instances/acted`,
      { params: { page: currentPage.value, size: pageSize.value } },
    );
    if (resp.success && resp.data) {
      instances.value = resp.data.content || [];
      total.value = resp.data.totalElements ?? 0;
    } else {
      notify(resp.message || '加载已处理审批失败', 'error');
    }
  } catch (error: unknown) {
    const message = error instanceof Error ? error.message : '加载已处理审批失败';
    notify(message, 'error');
    console.error('[ActedWorkflow] load failed:', message);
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

// 缺陷 30 (2026-09-01 LIUSHANMEN 生产): 审批链把采购单派给财务审, 而财务点开
// 自己审的单必跳 /403 —— 审批人看不见自己在审什么。
// ⛔ 修法不是把那条路由开给财务(见 approvalDocReach.ts 里的两条理由), 而是
//    够得着就跳转、够不着就开 owner 定的那个**只读速览抽屉**(不注册路由)。
function goToDetail(row: WorkflowInstanceRow): void {
  const id = row.businessEntityId;
  if (!id) return;
  const routeByModule: Record<string, string> = {
    PURCHASE_ORDER: `/procurement/orders/${id}`,
    SALES_ORDER: `/sales/orders/${id}`,
    INVENTORY_ADJUSTMENT: `/warehouse/stocktakes?stocktakeId=${id}`,
  };
  const target = routeByModule[row.moduleCode];
  if (!target) {
    notify(`暂不支持跳转模块：${row.moduleCode}`, 'info');
    return;
  }
  openApprovalDoc(target, row.moduleCode, id, row.moduleLabel || row.moduleCode);
}
// ── 缺陷 30: 够不着目标路由时的只读速览 ────────────────────────────────
const peekVisible = ref(false);
const peekOrderId = ref<string | null>(null);
const peekKind = ref<'sales' | 'purchase'>('purchase');

/** 打开单据: 够得着就跳转, 够不着就退到只读抽屉, 都不行才说清楚为什么。 */
function openApprovalDoc(target: string, moduleCode: string, entityId: string, label: string): void {
  if (isRouteReachable(router, authStore.currentRole, target, permissionStore.canAccess)) {
    router.push(target);
    return;
  }
  const kind = PEEKABLE_BY_MODULE[moduleCode];
  if (kind) {
    peekKind.value = kind;
    peekOrderId.value = entityId;
    peekVisible.value = true;
    return;
  }
  // ⛔ 不静默失败, 也不再把人送去 /403 丢掉上下文。
  notify(`你没有查看「${label}」详情的权限, 且该单据暂无只读速览`, 'info');
}


function formatTime(iso: string | null): string {
  if (!iso) return '-';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}


useWorkspaceListRefresh(load);
</script>

<template>
  <div class="personal-workflow">
    <UCard>
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <h3>已处理</h3>
            <CompatTag size="small" type="info">{{ total }} 条记录</CompatTag>
          </div>
          <CompatButton type="primary" :loading="loading" @click="load">刷新</CompatButton>
        </div>
      </template>

      <CompatTable :loading="loading" :data="instances" stripe>
        <template #empty><ListEmptyExplain empty-title="您还没有处理过审批" empty-hint="您审批通过或驳回过的单据会出现在这里。" /></template>
        <CompatTableColumn label="业务摘要" min-width="280">
          <template #default="{ row }"><span class="biz-summary">{{ row.businessSummary }}</span></template>
        </CompatTableColumn>
        <CompatTableColumn label="模块" width="120">
          <template #default="{ row }"><CompatTag size="small">{{ row.moduleLabel || enumLabel(row.moduleCode, MODULE_LABELS) }}</CompatTag></template>
        </CompatTableColumn>
        <CompatTableColumn label="发起人" width="120">
          <template #default="{ row }">{{ row.initiatedByUsername || '-' }}</template>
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
            <CompatTag v-if="row.currentNodeLabel" size="small" type="warning">{{ currentNodeText(row) }}</CompatTag>
            <span v-else class="text-muted">已完成</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="发起时间" width="160">
          <template #default="{ row }">{{ formatTime(row.initiatedAt) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="100" fixed="right">
          <template #default="{ row }"><CompatButton type="primary" link @click="goToDetail(row)">查看</CompatButton></template>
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
  <OrderPeekDrawer v-model:visible="peekVisible" :order-id="peekOrderId" :kind="peekKind" />
</template>

<style lang="scss" scoped>
.personal-workflow {
  padding: 16px;

  .card-header,
  .header-left {
    display: flex;
    align-items: center;
  }

  .card-header { justify-content: space-between; }
  .header-left { gap: 12px; }
  h3 { margin: 0; font-size: 16px; font-weight: 600; }
  .biz-summary { font-weight: 500; color: var(--cs-text); }
  .text-muted { color: var(--cs-muted); font-size: 13px; }
  .pagination-wrapper { margin-top: 16px; display: flex; justify-content: flex-end; }
}
</style>
