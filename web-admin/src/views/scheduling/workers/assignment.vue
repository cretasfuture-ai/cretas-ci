<script setup lang="ts">
/**
 * 人员分配页面
 * 管理工人分配到排程，支持AI优化
 */
import { ref, onMounted, computed } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { get } from '@/api/request';
import {
  getSchedulingPlans,
  getSchedulingPlan,
  assignWorkers,
  removeWorkerAssignment,
  getSchedulingCapabilities,
  workerCheckIn,
  workerCheckOut,
  isDemoSchedulingFactory,
  SchedulingPlan,
  WorkerAssignment
} from '@/api/scheduling';
import type { SchedulingCapabilities } from '@/api/scheduling';
import {
  CompatAlert,
  CompatButton,
  CompatCheckbox,
  CompatCheckboxGroup,
  CompatDialog,
  CompatEmpty,
  CompatIcon,
  CompatOption,
  CompatSelect,
  CompatTag,
} from '@/components/compat';
import { useSchedulingFeedback } from '../schedulingFeedback';
import type { TableRow } from '@/types/api';

const { notify, confirmBox, promptBox } = useSchedulingFeedback();

const authStore = useAuthStore();
const factoryId = computed(() => authStore.factoryId);

const loading = ref(false);
const plans = ref<SchedulingPlan[]>([]);
const selectedPlanId = ref<string | null>(null);
const selectedPlan = ref<SchedulingPlan | null>(null);
const availableWorkers = ref<TableRow[]>([]);
const capabilities = ref<SchedulingCapabilities | null>(null);
const workerOptimizationReason = computed(() => capabilities.value?.workerOptimization.reason
  || '能力状态加载失败，自动人员优化保持不可用；请检查网络后重试，或手动指派。');

// 分配对话框
const assignDialogVisible = ref(false);
const selectedScheduleId = ref<string | null>(null);
const selectedWorkerIds = ref<(string | number | boolean)[]>([]);

onMounted(() => {
  loadPlans();
  loadWorkers();
  loadCapabilities();
});

async function loadCapabilities() {
  if (!factoryId.value) return;
  try {
    const response = await getSchedulingCapabilities(factoryId.value);
    if (response.success && response.data) capabilities.value = response.data;
  } catch (error) {
    console.error('加载排程能力失败:', error);
  }
}

async function loadPlans() {
  if (!factoryId.value) return;

  try {
    const response = await getSchedulingPlans(factoryId.value, {
      status: 'confirmed',
      // page is 0-based per backend (mirrors scheduling/plans/list.vue's
      // `page - 1`); literal `page: 1` was silently requesting page 2 and
      // returning empty results whenever all confirmed plans fit on page 1.
      page: 0,
      size: 50
    });
    if (response.success && response.data) {
      plans.value = response.data.content || [];
      if (!selectedPlanId.value && plans.value.length > 0) {
        selectedPlanId.value = plans.value[0].id;
        await handlePlanChange();
      }
    } else if (response.success === false) {
      notify.error(response.message || '加载计划失败');
    }
  } catch (error: any) {
    console.error('加载计划失败:', error);
    if (!error?.actionHint) notify.error('加载计划列表失败');
  }
}

async function loadWorkers() {
  if (!factoryId.value) return;

  if (isDemoSchedulingFactory(factoryId.value)) {
    availableWorkers.value = [
      { id: 3101, fullName: '赵明', department: '卤制主操' },
      { id: 3102, fullName: '李蓉', department: '包装线长' },
      { id: 3103, fullName: '王磊', department: '包装操作' },
      { id: 3104, fullName: '周敏', department: '质检员' },
      { id: 4101, fullName: '顺达人力 / 陈师傅', department: '临时包装' },
    ];
    return;
  }

  try {
    // 加载可用工人列表
    // 🔴 2026-08-22: 改调只读名录(排班选工人不需要 hr 权限)。
    // ⚠️ 顺带修一个潜伏缺陷: 原来传的 `role: 'operator'` **分页列表端点根本不认**
    //   (按角色查是另一条路径 /users/role/{roleCode}) ⇒ 这里一直把**全厂的人**
    //   当成「可用工人」列出来, 而且不报错。名录的 roleCode 参数是真生效的。
    const response = await get(`/${factoryId.value}/users/directory`, {
      params: { roleCode: 'operator' }
    });
    if (response.success && response.data) {
      // ⚠️ 名录返回数组, 不是分页壳
      availableWorkers.value = Array.isArray(response.data) ? response.data : [];
    } else if (response.success === false) {
      notify.error(response.message || '加载工人列表失败');
    }
  } catch (error: any) {
    console.error('加载工人失败:', error);
    if (!error?.actionHint) notify.error('加载工人列表失败');
  }
}

async function handlePlanChange() {
  if (!selectedPlanId.value || !factoryId.value) return;

  loading.value = true;
  try {
    const response = await getSchedulingPlan(factoryId.value, selectedPlanId.value);
    if (response.success && response.data) {
      selectedPlan.value = response.data;
    }
  } catch (error: any) {
    console.error('加载计划详情失败:', error);
    if (!error?.actionHint) notify.error('加载计划详情失败');
  } finally {
    loading.value = false;
  }
}

function openAssignDialog(scheduleId: string) {
  selectedScheduleId.value = scheduleId;
  selectedWorkerIds.value = [];
  assignDialogVisible.value = true;
}

async function handleAssign() {
  if (!selectedScheduleId.value || !factoryId.value) return;

  if (selectedWorkerIds.value.length === 0) {
    notify.warning('请选择至少一个工人');
    return;
  }

  try {
    loading.value = true;
    const response = await assignWorkers(factoryId.value, {
      scheduleId: selectedScheduleId.value,
      workerIds: selectedWorkerIds.value.map(Number)
    });

    if (response.success) {
      notify.success('分配成功');
      assignDialogVisible.value = false;
      handlePlanChange();
    } else {
      notify.error(response.message || '分配失败');
    }
  } catch (error: any) {
    console.error('分配失败:', error);
    if (!error?.actionHint) notify.error('分配失败');
  } finally {
    loading.value = false;
  }
}

async function handleRemoveAssignment(assignment: WorkerAssignment) {
  try {
    await confirmBox(
      `确认移除 "${assignment.userName}" 的分配吗？`,
      '移除分配',
      { type: 'warning' }
    );

    loading.value = true;
    const response = await removeWorkerAssignment(factoryId.value!, assignment.id);
    if (response.success) {
      notify.success('已移除');
      handlePlanChange();
    } else {
      notify.error(response.message || '移除失败');
    }
  } catch (error: any) {
    if (error !== 'cancel' && error !== 'close') {
      console.error('移除失败:', error);
      if (!error?.actionHint) notify.error('移除失败');
    }
  } finally {
    loading.value = false;
  }
}

async function handleCheckIn(assignment: WorkerAssignment) {
  try {
    loading.value = true;
    const response = await workerCheckIn(factoryId.value!, assignment.id);
    if (response.success) {
      notify.success('签到成功');
      handlePlanChange();
    } else {
      notify.error(response.message || '签到失败');
    }
  } catch (error: any) {
    console.error('签到失败:', error);
    if (!error?.actionHint) notify.error('签到失败');
  } finally {
    loading.value = false;
  }
}

async function handleCheckOut(assignment: WorkerAssignment) {
  try {
    const { value: score } = await promptBox(
      '请输入绩效评分 (1-100)',
      '签退',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        inputValue: '80',
        inputPattern: /^([1-9]|[1-9][0-9]|100)$/,
        inputErrorMessage: '请输入1-100之间的数字'
      }
    );

    loading.value = true;
    const response = await workerCheckOut(factoryId.value!, assignment.id, Number(score));
    if (response.success) {
      notify.success('签退成功');
      handlePlanChange();
    } else {
      notify.error(response.message || '签退失败');
    }
  } catch (error: any) {
    if (error !== 'cancel' && error !== 'close') {
      console.error('签退失败:', error);
      if (!error?.actionHint) notify.error('签退失败');
    }
  } finally {
    loading.value = false;
  }
}

function openOptimizeDialog() {
  notify.warning(workerOptimizationReason.value);
}

function getStatusType(status: string) {
  const map: Record<string, string> = {
    assigned: 'info',
    checked_in: 'success',
    checked_out: 'default'
  };
  return map[status] || 'info';
}

function getStatusText(status: string) {
  const map: Record<string, string> = {
    assigned: '已分配',
    checked_in: '已签到',
    checked_out: '已签退'
  };
  return map[status] || status;
}
</script>

<template>
  <div class="workers-page" :class="{ 'pointer-events-none opacity-60': loading }" :aria-busy="loading || undefined">
    <!-- 页面头部 -->
    <div class="page-header">
      <div class="header-left">
        <h1>人员分配</h1>
        <CompatSelect
          v-model="selectedPlanId"
          placeholder="选择调度计划"
          style="width: 250px"
          @change="handlePlanChange"
        >
          <CompatOption
            v-for="plan in plans"
            :key="plan.id"
            :label="`${plan.planDate} - ${plan.totalBatches}批次`"
            :value="plan.id"
          />
        </CompatSelect>
      </div>
      <div class="header-right">
        <CompatButton
          type="primary"
          icon="i-lucide-sparkles"
          :disabled="!selectedPlan || capabilities?.workerOptimization.status !== 'AVAILABLE'"
          :title="workerOptimizationReason"
          @click="openOptimizeDialog"
        >
          AI 优化分配（暂不可用）
        </CompatButton>
      </div>
    </div>

    <CompatAlert
      v-if="capabilities?.workerOptimization.status !== 'AVAILABLE'"
      type="info"
      :closable="false"
      :title="workerOptimizationReason"
      description="请使用每个排程卡片上的“添加工人”进行人工指派。"
    />

    <!-- 排程工人分配 -->
    <div class="schedules-container" v-if="selectedPlan">
      <UCard
        v-for="schedule in selectedPlan.lineSchedules"
        :key="schedule.id"
        class="schedule-card"
      >
        <template #header>
          <div class="card-header">
            <div class="header-info">
              <span class="schedule-batch">{{ schedule.batchNumber }}</span>
              <span class="schedule-line">{{ schedule.productionLineName }}</span>
              <span class="schedule-metrics">
                目标数量：{{ schedule.targetQuantity ?? '未知' }}；已分配人数：{{ schedule.assignedWorkerCount ?? '未知' }}
              </span>
            </div>
            <CompatButton
              type="primary"
              size="small"
              icon="i-lucide-plus"
              @click="openAssignDialog(schedule.id)"
            >
              添加工人
            </CompatButton>
          </div>
        </template>

        <div class="workers-list" v-if="schedule.workerAssignments?.length">
          <div
            v-for="assignment in schedule.workerAssignments"
            :key="assignment.id"
            class="worker-item"
          >
            <div class="worker-avatar">
              <CompatIcon icon="i-lucide-user" />
            </div>
            <div class="worker-info">
              <div class="worker-name">
                {{ assignment.userName || '姓名未知' }}
                <CompatTag v-if="assignment.isTemporary" type="warning" size="small">临时工</CompatTag>
              </div>
              <div class="worker-meta">
                <span v-if="assignment.skillLevel !== undefined">技能等级: {{ assignment.skillLevel }}</span>
                <span v-if="assignment.workedHours">工时: {{ assignment.workedHours.toFixed(1) }}h</span>
              </div>
            </div>
            <div class="worker-status">
              <CompatTag :type="getStatusType(assignment.status)" size="small">
                {{ getStatusText(assignment.status) }}
              </CompatTag>
            </div>
            <div class="worker-actions">
              <template v-if="assignment.status === 'assigned'">
                <CompatButton type="success" size="small" circle icon="i-lucide-clock" @click="handleCheckIn(assignment)" title="签到" />
                <CompatButton type="danger" size="small" circle icon="i-lucide-trash-2" @click="handleRemoveAssignment(assignment)" title="移除" />
              </template>
              <template v-else-if="assignment.status === 'checked_in'">
                <CompatButton type="warning" size="small" circle icon="i-lucide-check" @click="handleCheckOut(assignment)" title="签退" />
              </template>
              <template v-else>
                <span class="performance-score" v-if="assignment.performanceScore">
                  绩效: {{ assignment.performanceScore }}
                </span>
              </template>
            </div>
          </div>
        </div>
        <CompatEmpty v-else description="暂无分配工人" :image-size="60" />
      </UCard>
    </div>

    <CompatEmpty v-else description="请选择调度计划" />

    <!-- 分配工人对话框 -->
    <CompatDialog v-model="assignDialogVisible" title="分配工人" width="600px">
      <div class="worker-select-list">
        <CompatCheckboxGroup v-model="selectedWorkerIds">
          <div
            v-for="worker in availableWorkers"
            :key="worker.id"
            class="worker-select-item"
          >
            <CompatCheckbox :value="worker.id">
              <div class="worker-select-info">
                <span class="worker-name">{{ worker.fullName || worker.name || '姓名未知' }}</span>
                <span v-if="worker.department || worker.roleCode" class="worker-role">{{ worker.department || worker.roleCode }}</span>
              </div>
            </CompatCheckbox>
          </div>
        </CompatCheckboxGroup>
      </div>
      <template #footer>
        <CompatButton @click="assignDialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" @click="handleAssign" :loading="loading">确定分配</CompatButton>
      </template>
    </CompatDialog>

  </div>
</template>

<style lang="scss" scoped>
.workers-page {
  padding: 20px;
  background: var(--cs-surface-subtle);
  min-height: 100%;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;

  .header-left {
    display: flex;
    align-items: center;
    gap: 16px;

    h1 {
      font-size: 20px;
      font-weight: 600;
      color: var(--cs-text);
      margin: 0;
    }
  }
}

.schedules-container {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(400px, 1fr));
  gap: 20px;
  margin-top: 16px;
}

.schedule-card {
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;

    .header-info {
      display: flex;
      flex-direction: column;
      gap: 4px;

      .schedule-batch {
        font-weight: 600;
        color: var(--cs-text);
      }

      .schedule-line {
        font-size: 12px;
        color: var(--cs-muted);
      }
    }
  }
}

.workers-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.worker-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  background: var(--cs-surface-subtle);
  border-radius: 8px;

  .worker-avatar {
    width: 40px;
    height: 40px;
    border-radius: 50%;
    background: var(--cs-primary);
    display: flex;
    align-items: center;
    justify-content: center;
    color: white;
    font-size: 20px;
  }

  .worker-info {
    flex: 1;

    .worker-name {
      font-weight: 600;
      color: var(--cs-text);
      display: flex;
      align-items: center;
      gap: 8px;
    }

    .worker-meta {
      font-size: 12px;
      color: var(--cs-muted);
      display: flex;
      gap: 12px;
    }
  }

  .worker-actions {
    display: flex;
    gap: 8px;
    align-items: center;

    .performance-score {
      font-size: 12px;
      color: var(--cs-success);
      font-weight: 600;
    }
  }
}

.worker-select-list {
  max-height: 400px;
  overflow-y: auto;
}

.worker-select-item {
  padding: 8px 0;
  border-bottom: 1px solid var(--cs-border);

  &:last-child {
    border-bottom: none;
  }

  .worker-select-info {
    display: flex;
    align-items: center;
    gap: 12px;

    .worker-name {
      font-weight: 600;
    }

    .worker-role {
      font-size: 12px;
      color: var(--cs-muted);
    }
  }
}
</style>
