<script setup lang="ts">
import ListEmptyExplain from '@/components/common/ListEmptyExplain.vue';
/**
 * 调度计划列表
 * 支持搜索、筛选、创建、查看详情
 */
import { ref, onMounted, computed } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import CanvasAwareWrapper from '@/components/canvas/CanvasAwareWrapper.vue';
import { usePermissionStore } from '@/store/modules/permission';
import {
  getSchedulingPlans,
  confirmSchedulingPlan,
  cancelSchedulingPlan,
  SchedulingPlan
} from '@/api/scheduling';
import {
  CompatButton,
  CompatDatePicker,
  CompatIcon,
  CompatOption,
  CompatPagination,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useSchedulingFeedback } from '../schedulingFeedback';
import { formatDateTimeCell } from '@/utils/tableFormatters';
import { formatDateTime } from '@/utils/dateFormat';

const { notify, confirmBox, promptBox } = useSchedulingFeedback();

const router = useRouter();
const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('production'));

const loading = ref(false);
const tableData = ref<SchedulingPlan[]>([]);
const pagination = ref({ page: 1, size: 10, total: 0 });
const searchForm = ref({
  status: '',
  startDate: '',
  endDate: ''
});

onMounted(() => {
  loadData();
});

async function loadData() {
  if (!factoryId.value) return;

  loading.value = true;
  try {
    const response = await getSchedulingPlans(factoryId.value, {
      page: pagination.value.page - 1,
      size: pagination.value.size,
      status: searchForm.value.status || undefined,
      startDate: searchForm.value.startDate || undefined,
      endDate: searchForm.value.endDate || undefined
    });

    if (response.success && response.data) {
      tableData.value = response.data.content || [];
      pagination.value.total = response.data.totalElements || 0;
    } else if (response.success === false) {
      notify.error(response.message || '加载调度计划失败');
    }
  } catch (error: any) {
    // Interceptor already shows specific sticky toast for ApiError.
    console.error('加载失败:', error);
  } finally {
    loading.value = false;
  }
}

function handleSearch() {
  pagination.value.page = 1;
  loadData();
}

function handleReset() {
  searchForm.value = { status: '', startDate: '', endDate: '' };
  handleSearch();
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

function handleCreate() {
  router.push('/scheduling/plans/create');
}

function handleView(row: SchedulingPlan) {
  router.push(`/scheduling/plans/${row.id}`);
}

async function handleConfirm(row: SchedulingPlan) {
  try {
    await confirmBox(
      `确认要确认调度计划 "${row.planDate}" 吗？确认后计划将进入执行阶段。`,
      '确认计划',
      { type: 'warning' }
    );

    loading.value = true;
    const response = await confirmSchedulingPlan(factoryId.value!, row.id);
    if (response.success) {
      notify.success('计划已确认');
      loadData();
    } else {
      notify.error(response.message || '确认失败');
    }
  } catch (error: any) {
    if (error !== 'cancel' && error !== 'close') {
      console.error('确认失败:', error);
      if (!error?.actionHint) notify.error('确认失败');
    }
  } finally {
    loading.value = false;
  }
}

async function handleCancel(row: SchedulingPlan) {
  try {
    const { value: reason } = await promptBox(
      '请输入取消原因',
      '取消计划',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        inputPattern: /.+/,
        inputErrorMessage: '请输入取消原因'
      }
    );

    loading.value = true;
    const response = await cancelSchedulingPlan(factoryId.value!, row.id, reason);
    if (response.success) {
      notify.success(response.message || '计划已取消');
      loadData();
    } else {
      notify.error(response.message || '取消失败');
    }
  } catch (error: any) {
    if (error !== 'cancel' && error !== 'close') {
      console.error('取消失败:', error);
      if (!error?.actionHint) notify.error('取消失败');
    }
  } finally {
    loading.value = false;
  }
}

function getStatusType(status: string) {
  const map: Record<string, string> = {
    draft: 'info',
    confirmed: 'primary',
    in_progress: 'warning',
    completed: 'success',
    cancelled: 'danger'
  };
  return map[status] || 'info';
}

function getStatusText(status: string) {
  const map: Record<string, string> = {
    draft: '草稿',
    confirmed: '已确认',
    in_progress: '进行中',
    completed: '已完成',
    cancelled: '已取消'
  };
  return map[status] || status;
}

function formatProbability(prob: number) {
  if (prob === null || prob === undefined) return '-';
  return (prob * 100).toFixed(0) + '%';
}

function getProbabilityClass(prob: number) {
  if (prob >= 0.9) return 'prob-high';
  if (prob >= 0.7) return 'prob-medium';
  if (prob >= 0.5) return 'prob-low';
  return 'prob-critical';
}
</script>

<template>
  <CanvasAwareWrapper module-code="scheduling">
  <div class="page-wrapper">
    <UCard class="page-card" :ui="{ header: 'px-5 py-4 border-b border-[var(--cs-border)]', body: 'flex flex-1 flex-col p-5' }">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">调度计划列表</span>
            <span class="data-count">共 {{ pagination.total }} 条记录</span>
          </div>
          <div class="header-right">
            <CompatButton v-if="canWrite" type="primary" icon="i-lucide-plus" @click="handleCreate">
              创建计划
            </CompatButton>
          </div>
        </div>
      </template>

      <!-- 搜索区域 -->
      <div class="search-bar">
        <CompatDatePicker
          v-model="searchForm.startDate"
          type="date"
          placeholder="开始日期"
          value-format="YYYY-MM-DD"
          style="width: 150px"
        />
        <CompatDatePicker
          v-model="searchForm.endDate"
          type="date"
          placeholder="结束日期"
          value-format="YYYY-MM-DD"
          style="width: 150px"
        />
        <CompatSelect v-model="searchForm.status" placeholder="全部状态" clearable style="width: 120px">
          <CompatOption label="草稿" value="draft" />
          <CompatOption label="已确认" value="confirmed" />
          <CompatOption label="进行中" value="in_progress" />
          <CompatOption label="已完成" value="completed" />
          <CompatOption label="已取消" value="cancelled" />
        </CompatSelect>
        <CompatButton type="primary" icon="i-lucide-search" @click="handleSearch">搜索</CompatButton>
        <CompatButton icon="i-lucide-refresh-cw" @click="handleReset">重置</CompatButton>
      </div>

      <!-- 数据表格 -->
      <CompatTable class="plans-table" :data="tableData" :loading="loading" stripe border style="width: 100%">
        <template #empty><ListEmptyExplain empty-title="还没有调度计划" empty-hint="生产订单排程后会生成调度计划；先在「生产计划」里下达订单，再来这里查看。" /></template>
        <CompatTableColumn prop="planDate" label="计划日期" min-width="150" align="center">
          <template #default="{ row }">
            <div class="date-cell">
              <CompatIcon icon="i-lucide-calendar" />
              <span>{{ row.planDate }}</span>
            </div>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="status" label="状态" min-width="100" align="center">
          <template #default="{ row }">
            <CompatTag :type="getStatusType(row.status)" size="small">
              {{ getStatusText(row.status) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="totalBatches" label="批次数" min-width="88" align="center" />
        <CompatTableColumn prop="totalWorkers" label="工人数" min-width="88" align="center" />
        <CompatTableColumn prop="averageCompletionProbability" label="平均完成概率" min-width="130" align="center">
          <template #default="{ row }">
            <span :class="getProbabilityClass(row.averageCompletionProbability)">
              {{ formatProbability(row.averageCompletionProbability) }}
            </span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="lineSchedules" label="排程数" min-width="88" align="center">
          <template #default="{ row }">
            {{ row.lineSchedules?.length || 0 }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="createdAt" label="创建时间" min-width="170" :formatter="formatDateTimeCell" />
        <CompatTableColumn prop="confirmedAt" label="确认时间" min-width="170">
          <template #default="{ row }">
            {{ formatDateTime(row.confirmedAt) }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="200" fixed="right" align="center">
          <template #default="{ row }">
            <CompatButton type="primary" link size="small" icon="i-lucide-eye" @click="handleView(row)">
              查看
            </CompatButton>
            <template v-if="canWrite">
              <CompatButton
                v-if="row.status === 'draft'"
                type="success"
                link
                size="small"
                icon="i-lucide-check"
                @click="handleConfirm(row)"
              >
                确认
              </CompatButton>
              <CompatButton
                v-if="row.status === 'draft' || row.status === 'confirmed'"
                type="danger"
                link
                size="small"
                icon="i-lucide-x"
                @click="handleCancel(row)"
              >
                取消
              </CompatButton>
            </template>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <!-- 分页 -->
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
  </div>
  </CanvasAwareWrapper>
</template>

<style lang="scss" scoped>
.page-wrapper {
  height: 100%;
  width: 100%;
  display: flex;
  flex-direction: column;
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
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}

.plans-table {
  flex: 1;
}

.pagination-wrapper {
  display: flex;
  justify-content: flex-end;
  padding-top: 16px;
  border-top: 1px solid var(--cs-border);
  margin-top: 16px;
}

.date-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  white-space: nowrap;
}

.prob-high {
  color: var(--cs-success);
  font-weight: 600;
}

.prob-medium {
  color: var(--cs-warning);
  font-weight: 600;
}

.prob-low {
  color: var(--cs-danger);
  font-weight: 600;
}

.prob-critical {
  color: var(--cs-muted);
  font-weight: 600;
}
</style>
