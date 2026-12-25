<script setup lang="ts">
/**
 * 工作流处理 (admin) — Sprint 6 W1-B (C-MENU-PERSONAL-VIEW deferred sub 2).
 *
 * Round 12 §D X4: HJ ERP 工作流 6 sub-menu 之一. 给 super-admin / platform_admin
 * 看全局视角 — 跨 module 跨 initiator 跨 role 列出 factory 下所有 RUNNING 实例.
 *
 * 用途:
 *   - 排查卡住的流程 (谁在审, 多久没动)
 *   - 跨部门协调 (找负责人)
 *   - bulk admin 操作 — W4+ 加 force-cancel / delegate (本 MVP 暂不实现)
 *
 * 数据源: GET /api/mobile/{factoryId}/workflow/instances/admin-running
 *   - Backend: WorkflowEngineService.listAllRunning(factoryId, pageable)
 *   - RBAC: @PreAuthorize("hasAnyRole('FACTORY_SUPER_ADMIN', 'PLATFORM_ADMIN')")
 *   - 非 super-admin 调用 → 403
 *
 * 与 personal view 差异:
 *   - my-created: 按 initiator 过滤
 *   - my-participated: 按 actor join history
 *   - admin-running: 无过滤, 仅 status=RUNNING (super-admin 视角)
 *
 * Deferred (Sprint 6 W4+):
 *   - bulk actions (force-cancel, delegate)
 *   - filters (module, initiator, time range)
 *   - 当前 active 节点 count 列
 *
 * @since 2026-05-19 (Sprint 6 W1-B)
 */
import { ref, computed } from 'vue';
import { useWorkspaceListRefresh } from '@/composables/useWorkspaceListRefresh';
import { enumLabel } from '@/utils/enumDisplay';
import { MODULE_LABELS } from './moduleLabels';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { get } from '@/api/request';
import {
  CompatAlert,
  CompatButton,
  CompatEmpty,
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
const currentRole = computed(() => authStore.currentRole);

// 前端预判 — 非 super-admin / platform_admin 直接显示提示, 不发请求
const isAdminEligible = computed(() => {
  const r = currentRole.value;
  return r === 'factory_super_admin' || r === 'platform_admin';
});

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
  if (!isAdminEligible.value) {
    notify('此功能仅供管理员访问 (需 factory_super_admin / platform_admin 角色)', 'warning');
    return;
  }
  loading.value = true;
  try {
    const resp = await get<PageResp>(
      `/${factoryId.value}/workflow/instances/admin-running`,
      { params: { page: currentPage.value, size: pageSize.value } },
    );
    if (resp.success && resp.data) {
      instances.value = resp.data.content || [];
      total.value = resp.data.totalElements ?? 0;
    } else {
      notify(resp.message || '加载 admin 工作流列表失败', 'error');
    }
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : '加载 admin 工作流列表失败';
    notify(msg, 'error');
    // eslint-disable-next-line no-console
    console.error('[AdminRunningWorkflow] load failed:', msg);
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


function pendingDays(iso: string | null): number {
  if (!iso) return 0;
  try {
    const d = new Date(iso).getTime();
    const now = Date.now();
    return Math.floor((now - d) / (1000 * 60 * 60 * 24));
  } catch {
    return 0;
  }
}

useWorkspaceListRefresh(async () => {
  if (isAdminEligible.value) {
    await load();
  }
});
</script>

<template>
  <div class="admin-running-workflow">
    <UCard v-if="!isAdminEligible">
      <CompatEmpty description="此功能仅供管理员访问">
        <template #image>
          <UIcon name="i-lucide-triangle-alert" class="size-16 text-[var(--cs-muted)]" />
        </template>
        <p class="permission-hint">
          需 <code>factory_super_admin</code> 或 <code>platform_admin</code> 角色.
        </p>
        <p class="permission-hint">
          如需访问全局工作流, 请联系系统管理员开通权限.
        </p>
      </CompatEmpty>
    </UCard>

    <UCard v-else>
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <h3>工作流处理 (admin 全局视图)</h3>
            <CompatTag size="small" type="info">{{ total }} 条 RUNNING</CompatTag>
            <CompatTag size="small" type="warning">仅 super-admin 可见</CompatTag>
          </div>
          <div class="header-right">
            <CompatButton type="primary" :loading="loading" @click="load">刷新</CompatButton>
          </div>
        </div>
      </template>

      <CompatAlert
        title="说明"
        type="info"
        :closable="false"
        show-icon
      >
        <p>跨 module / initiator / role 展示 factory 内所有 RUNNING 工作流. 用于排查卡住流程、跨部门协调.</p>
        <p>批量操作 (强制取消 / 委派审批人) 尚未开放.</p>
      </CompatAlert>

      <CompatTable
        :loading="loading"
        :data="instances"
        stripe
        empty-text="工厂内无正在运行的工作流"
        style="margin-top: 12px;"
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
            <span v-else class="text-muted">-</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="发起时间" width="160">
          <template #default="{ row }">{{ formatTime(row.initiatedAt) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="已挂起" width="100">
          <template #default="{ row }">
            <CompatTag
              :type="pendingDays(row.initiatedAt) > 3 ? 'danger' : 'info'"
              size="small"
            >
              {{ pendingDays(row.initiatedAt) }} 天
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <CompatButton type="primary" link @click="goToDetail(row)">查看</CompatButton>
            <!-- Sprint 6 W4+ 加: 强制取消 / 委派审批人 -->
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
.admin-running-workflow {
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

  .permission-hint {
    margin: 8px 0;
    color: var(--cs-muted);
    font-size: 14px;

    code {
      background: var(--cs-surface-subtle);
      padding: 2px 6px;
      border-radius: 3px;
      font-family: monospace;
      color: var(--cs-warning);
    }
  }

  .pagination-wrapper {
    margin-top: 16px;
    display: flex;
    justify-content: flex-end;
  }
}
</style>
