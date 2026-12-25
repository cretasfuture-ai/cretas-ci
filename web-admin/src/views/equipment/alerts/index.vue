<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get, put } from '@/api/request';
import {
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatInput,
  CompatOption,
  CompatPagination,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useToast } from '@nuxt/ui/composables/useToast';
import { useOverlay } from '@nuxt/ui/composables/useOverlay';
import CompatMessageDialog from '@/components/compat/CompatMessageDialog.vue';
import type { BoxMode, BoxOptions, BoxResult } from '@/components/compat/messageContracts';
import '@/components/compat/messages.css';
import type { TableRow } from '@/types/api';

const toast = useToast();
const overlay = useOverlay();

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

async function openMessageBox(mode: BoxMode, message: string, title: string, options: BoxOptions = {}): Promise<BoxResult> {
  const instance = overlay.create(CompatMessageDialog, {
    destroyOnClose: true,
    props: { mode, title, message, options },
  });
  const result = await instance.open() as BoxResult;
  if (result.action !== 'confirm') {
    throw result.action === 'close' && !options.distinguishCancelAndClose ? 'cancel' : result.action;
  }
  return result;
}

const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('equipment'));

const loading = ref(false);
const tableData = ref<TableRow[]>([]);
const pagination = ref({ page: 1, size: 10, total: 0 });
const searchForm = ref({
  keyword: '',
  severity: '',
  status: ''
});

// 统计数据
const statistics = ref({
  total: 0,
  critical: 0,
  warning: 0,
  resolved: 0
});

onMounted(() => {
  loadData();
  loadStatistics();
});

async function loadData() {
  if (!factoryId.value) return;

  loading.value = true;
  try {
    const params: Record<string, string | number> = {
      page: pagination.value.page,
      size: pagination.value.size
    };
    if (searchForm.value.keyword) params.keyword = searchForm.value.keyword;
    if (searchForm.value.severity) params.severity = searchForm.value.severity;
    if (searchForm.value.status) params.status = searchForm.value.status;
    const response = await get(`/${factoryId.value}/equipment-alerts`, { params });
    if (response.success && response.data) {
      tableData.value = response.data.content || [];
      pagination.value.total = response.data.totalElements || 0;
    } else if (response.success === false) {
      notify(response.message || '加载数据失败', 'error');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast for ApiError.
    console.error('加载失败:', error);
  } finally {
    loading.value = false;
  }
}

async function loadStatistics() {
  if (!factoryId.value) return;
  try {
    const response = await get(`/${factoryId.value}/equipment-alerts/stats`);
    if (response.success && response.data) {
      statistics.value = response.data;
    } else if (response.success === false) {
      notify(response.message || '加载统计失败', 'error');
    }
  } catch (error) {
    console.error('加载统计失败:', error);
    notify('加载统计失败', 'error');
  }
}

function handleSearch() {
  pagination.value.page = 1;
  loadData();
  loadStatistics();
}

function handleRefresh() {
  searchForm.value = { keyword: '', severity: '', status: '' };
  pagination.value.page = 1;
  loadData();
  loadStatistics();
}

function handlePageChange(page: number) {
  pagination.value.page = page;
  loadData();
}

function handleSizeChange(size: number) {
  pagination.value.size = size;
  pagination.value.page = 1;
  loadData();
}

async function handleResolve(row: TableRow) {
  try {
    const { value } = await openMessageBox('prompt', '请输入处理说明', '处理告警', {
      inputPattern: /.+/,
      inputErrorMessage: '请输入处理说明'
    });
    const response = await put(`/${factoryId.value}/equipment-alerts/${row.id}/resolve`, {
      resolution: value
    });
    if (response.success) {
      notify('已处理', 'success');
      loadData();
      loadStatistics();
    } else {
      notify(response.message || '处理失败', 'error');
    }
  } catch (error) {
    // Interceptor shows specific toast; dedupe fallback
    if (error !== 'cancel') console.error('[失败]', error);
  }
}

async function handleAcknowledge(row: TableRow) {
  try {
    await openMessageBox('confirm', '确定确认此告警?', '提示', { type: 'warning' });
    const response = await put(`/${factoryId.value}/equipment-alerts/${row.id}/acknowledge`);
    if (response.success) {
      notify('已确认', 'success');
      loadData();
      loadStatistics();
    } else {
      notify(response.message || '操作失败', 'error');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast for ApiError (request.ts).
    // Retained catch to prevent uncaught; log for debug.
    if (error !== 'cancel') console.error('[提交失败]', error);
  }
}

function getSeverityType(severity: string) {
  const map: Record<string, string> = {
    CRITICAL: 'danger',
    HIGH: 'danger',
    MEDIUM: 'warning',
    LOW: 'info'
  };
  return map[severity] || 'info';
}

function getSeverityText(severity: string) {
  const map: Record<string, string> = {
    CRITICAL: '严重',
    HIGH: '高',
    MEDIUM: '中',
    LOW: '低'
  };
  return map[severity] || severity;
}

function getStatusType(status: string) {
  const map: Record<string, string> = {
    ACTIVE: 'danger',
    ACKNOWLEDGED: 'warning',
    RESOLVED: 'success'
  };
  return map[status] || 'info';
}

function getStatusText(status: string) {
  const map: Record<string, string> = {
    ACTIVE: '活跃',
    ACKNOWLEDGED: '已确认',
    RESOLVED: '已处理'
  };
  return map[status] || status;
}

function getAlertTypeText(type: string) {
  const map: Record<string, string> = {
    TEMPERATURE: '温度异常',
    VIBRATION: '振动异常',
    POWER: '电力异常',
    MALFUNCTION: '设备故障',
    MAINTENANCE_DUE: '维护到期',
    // chart audit P2-1: backend may emit these without FE translations.
    PERFORMANCE_LOW: '性能下降',
    PERFORMANCE_HIGH: '性能异常上升',
    PRESSURE: '压力异常',
    HUMIDITY: '湿度异常',
    OFFLINE: '设备离线',
    OTHER: '其他'
  };
  return map[type] || type;
}

// 告警详情弹窗
const detailVisible = ref(false);
const detailRow = ref<TableRow>({});

function handleDetail(row: TableRow) {
  detailRow.value = row;
  detailVisible.value = true;
}
</script>

<template>
  <div class="page-wrapper">
    <!-- 统计卡片 -->
    <div class="statistics-row">
      <UCard class="stat-card">
        <div class="stat-content">
          <div class="stat-value">{{ statistics.total }}</div>
          <div class="stat-label">总告警数</div>
        </div>
      </UCard>
      <UCard class="stat-card danger">
        <div class="stat-content">
          <div class="stat-value">{{ statistics.critical }}</div>
          <div class="stat-label">严重告警</div>
        </div>
      </UCard>
      <UCard class="stat-card warning">
        <div class="stat-content">
          <div class="stat-value">{{ statistics.warning }}</div>
          <div class="stat-label">警告</div>
        </div>
      </UCard>
      <UCard class="stat-card success">
        <div class="stat-content">
          <div class="stat-value">{{ statistics.resolved }}</div>
          <div class="stat-label">已处理</div>
        </div>
      </UCard>
    </div>

    <UCard class="page-card" :ui="{ header: 'px-5 py-4 border-b border-[var(--cs-border)]', body: 'flex flex-1 flex-col p-5' }">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">告警管理</span>
            <span class="data-count">共 {{ pagination.total }} 条告警</span>
          </div>
        </div>
      </template>

      <div class="search-bar">
        <CompatInput
          v-model="searchForm.keyword"
          placeholder="搜索设备名称/告警信息"
          prefix-icon="i-lucide-search"
          clearable
          style="width: 280px"
          @keyup.enter="handleSearch"
        />
        <CompatSelect v-model="searchForm.severity" placeholder="严重程度" clearable style="width: 130px">
          <CompatOption label="严重" value="CRITICAL" />
          <CompatOption label="高" value="HIGH" />
          <CompatOption label="中" value="MEDIUM" />
          <CompatOption label="低" value="LOW" />
        </CompatSelect>
        <CompatSelect v-model="searchForm.status" placeholder="状态" clearable style="width: 130px">
          <CompatOption label="活跃" value="ACTIVE" />
          <CompatOption label="已确认" value="ACKNOWLEDGED" />
          <CompatOption label="已处理" value="RESOLVED" />
        </CompatSelect>
        <CompatButton type="primary" icon="i-lucide-search" @click="handleSearch">搜索</CompatButton>
        <CompatButton icon="i-lucide-refresh-cw" @click="handleRefresh">重置</CompatButton>
      </div>

      <CompatTable :data="tableData" :loading="loading" empty-text="暂无数据" stripe border class="flex-1" style="width: 100%">
        <CompatTableColumn prop="equipmentName" label="设备名称" min-width="150" show-overflow-tooltip />
        <CompatTableColumn prop="alertType" label="告警类型" width="120" align="center">
          <template #default="{ row }">
            {{ getAlertTypeText(row.alertType) }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="severity" label="严重程度" width="100" align="center">
          <template #default="{ row }">
            <CompatTag :type="getSeverityType(row.severity)" size="small">
              {{ getSeverityText(row.severity) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="message" label="告警信息" min-width="200" show-overflow-tooltip />
        <CompatTableColumn prop="status" label="状态" width="100" align="center">
          <template #default="{ row }">
            <CompatTag :type="getStatusType(row.status)" size="small">
              {{ getStatusText(row.status) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="发生时间" width="180">
          <template #default="{ row }">
            {{ row.createdAt ? row.createdAt.replace('T', ' ').substring(0, 19) : '-' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="resolvedAt" label="处理时间" width="180">
          <template #default="{ row }">
            {{ row.resolvedAt || '-' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="200" fixed="right" align="center">
          <template #default="{ row }">
            <div class="inline-flex items-center justify-center gap-1.5 whitespace-nowrap">
              <CompatButton type="primary" link size="small" @click="handleDetail(row)">详情</CompatButton>
              <CompatButton
                v-if="canWrite && row.status === 'ACTIVE'"
                type="warning"
                link
                size="small"
                icon="i-lucide-bell"
                @click="handleAcknowledge(row)"
              >确认</CompatButton>
              <CompatButton
                v-if="canWrite && row.status !== 'RESOLVED'"
                type="success"
                link
                size="small"
                icon="i-lucide-check"
                @click="handleResolve(row)"
              >处理</CompatButton>
            </div>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <div class="pagination-wrapper">
        <CompatPagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.size"
          :page-sizes="[10, 20, 50, 100]"
          :total="pagination.total"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="handlePageChange"
          @size-change="handleSizeChange"
        />
      </div>
    </UCard>

    <CompatDialog v-model="detailVisible" title="告警详情" width="520px">
      <CompatDescriptions :column="1" border>
        <CompatDescriptionsItem label="设备名称">{{ detailRow.equipmentName || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="告警类型">{{ getAlertTypeText(detailRow.alertType) }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="严重程度">
          <CompatTag :type="getSeverityType(detailRow.severity)" size="small">
            {{ getSeverityText(detailRow.severity) }}
          </CompatTag>
        </CompatDescriptionsItem>
        <CompatDescriptionsItem label="告警信息">{{ detailRow.message || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="状态">
          <CompatTag :type="getStatusType(detailRow.status)" size="small">
            {{ getStatusText(detailRow.status) }}
          </CompatTag>
        </CompatDescriptionsItem>
        <CompatDescriptionsItem label="发生时间">{{ detailRow.createdAt ? detailRow.createdAt.replace('T', ' ').substring(0, 19) : '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="处理时间">{{ detailRow.resolvedAt || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="处理说明">{{ detailRow.resolution || '-' }}</CompatDescriptionsItem>
      </CompatDescriptions>
    </CompatDialog>
  </div>
</template>

<style lang="scss" scoped>
.page-wrapper {
  height: 100%;
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.statistics-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
}

.stat-card {
  .stat-content {
    text-align: center;
    padding: 8px 0;
  }

  .stat-value {
    font-size: 28px;
    font-weight: 600;
    color: var(--cs-primary);
  }

  .stat-label {
    font-size: 14px;
    color: var(--cs-muted);
    margin-top: 8px;
  }

  &.warning .stat-value {
    color: var(--cs-warning);
  }

  &.danger .stat-value {
    color: var(--cs-danger);
  }

  &.success .stat-value {
    color: var(--cs-success);
  }
}

.page-card {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;

  .header-left {
    display: flex;
    align-items: baseline;
    gap: 12px;

    .page-title {
      font-size: 16px;
      font-weight: 600;
      color: var(--cs-text);
    }

    .data-count {
      font-size: 13px;
      color: var(--cs-muted);
    }
  }
}

.search-bar {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}

.pagination-wrapper {
  display: flex;
  justify-content: flex-end;
  padding-top: 16px;
  border-top: 1px solid var(--cs-border);
  margin-top: 16px;
}
</style>
