<script setup lang="ts">
import { useWorkspaceListRefresh } from '@/composables/useWorkspaceListRefresh';
import ListEmptyExplain from '@/components/common/ListEmptyExplain.vue';
/** Personal OA "抄送我的": notify-node instances addressed to the current user or role. */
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
      `/${factoryId.value}/workflow/instances/copied`,
      { params: { page: currentPage.value, size: pageSize.value } },
    );
    if (resp.success && resp.data) {
      instances.value = resp.data.content || [];
      total.value = resp.data.totalElements ?? 0;
    } else {
      notify(resp.message || '加载抄送我的失败', 'error');
    }
  } catch (error: unknown) {
    const message = error instanceof Error ? error.message : '加载抄送我的失败';
    notify(message, 'error');
    console.error('[CopiedWorkflow] load failed:', message);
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
    notify(`暂不支持跳转模块：${row.moduleCode}`, 'info');
  }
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
            <h3>抄送我的</h3>
            <CompatTag size="small" type="info">{{ total }} 条记录</CompatTag>
          </div>
          <CompatButton type="primary" :loading="loading" @click="load">刷新</CompatButton>
        </div>
      </template>

      <CompatTable :loading="loading" :data="instances" stripe>
        <template #empty><ListEmptyExplain empty-title="没有抄送给您的审批" empty-hint="别人发起审批时把您设为抄送人，单据会出现在这里。" /></template>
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