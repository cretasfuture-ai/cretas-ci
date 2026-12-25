<script setup lang="ts">
import ListEmptyExplain from '@/components/common/ListEmptyExplain.vue';
import { CS_TOKENS } from '@/styles/csTokens';
/**
 * 实时监控大屏
 * 显示当前生产状态、进度、概率、告警
 */
import { ref, onMounted, computed, onUnmounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import {
  getSchedulingDashboard,
  getSchedulingPlans,
  getRealtimeMonitor,
  SchedulingDashboard,
  SchedulingPlan
} from '@/api/scheduling';
import {
  CompatButton,
  CompatIcon,
  CompatOption,
  CompatProgress,
  CompatSelect,
  CompatTag,
} from '@/components/compat';
import { useSchedulingFeedback } from '../schedulingFeedback';
import echarts from '@/utils/echarts';
// chart-insight: BAR (progress → RANKING) + PIE (probability → PROPORTION)
import ChartInsight from '@/views/smart-bi/components/ChartInsight.vue';
import { useChartInsight } from '@/composables/useChartInsight';
import { formatWorkerCount, lineUtilizationDisplay, probabilityChartPoints, progressChartPoints } from './dashboardDisplay';
import type { ChartWithMeta } from '@/views/smart-bi/components/chartInsight';

const { notify } = useSchedulingFeedback();

const authStore = useAuthStore();
const factoryId = computed(() => authStore.factoryId);

const loading = ref(false);
const dashboard = ref<SchedulingDashboard | null>(null);
const lineUtilization = computed(() => lineUtilizationDisplay(dashboard.value));
const todayPlans = ref<SchedulingPlan[]>([]);
const selectedPlanId = ref<string | null>(null);
const refreshInterval = ref<number | null>(null);
const lastUpdated = ref<Date | null>(null);

// 图表
const progressChart = ref<echarts.ECharts | null>(null);
const probabilityChart = ref<echarts.ECharts | null>(null);
const progressContainer = ref<HTMLElement | null>(null);
const probabilityContainer = ref<HTMLElement | null>(null);

// chart-insight reactive sources (updated whenever chart data changes)
const progressChartData = ref<ChartWithMeta | null>(null);   // BAR → RANKING
const probabilityChartData = ref<ChartWithMeta | null>(null); // PIE → PROPORTION

// perms: scheduling realtime has no finance metrics (quantity/pct domain)
const schedulePerms = { canViewFinance: false };

const { insight: progressInsight, loading: progressInsightLoading } = useChartInsight(
  () => progressChartData.value ? { chart: progressChartData.value } : null,
  () => schedulePerms,
  { factoryId: () => factoryId.value ?? '' },
);

const { insight: probabilityInsight, loading: probabilityInsightLoading } = useChartInsight(
  () => probabilityChartData.value ? { chart: probabilityChartData.value } : null,
  () => schedulePerms,
  { factoryId: () => factoryId.value ?? '' },
);

onMounted(async () => {
  await loadPlans();
  initCharts();
  // 每15秒刷新
  refreshInterval.value = window.setInterval(() => {
    loadData(true);
  }, 15000);
});

let resizeRaf = 0;
function handleResize() {
  if (resizeRaf) return;
  resizeRaf = requestAnimationFrame(() => {
    resizeRaf = 0;
    progressChart.value?.resize();
    probabilityChart.value?.resize();
  });
}

let resizeObserver: ResizeObserver | null = null;

onUnmounted(() => {
  resizeObserver?.disconnect();
  if (resizeRaf) cancelAnimationFrame(resizeRaf);
  if (refreshInterval.value) {
    clearInterval(refreshInterval.value);
  }
  window.removeEventListener('resize', handleResize);
  progressChart.value?.dispose();
  probabilityChart.value?.dispose();
});

async function loadPlans() {
  if (!factoryId.value) return;

  try {
    // NOTE: no startDate/endDate filter here on purpose — this call only
    // populates the "选择调度计划" dropdown (todayPlans) + auto-select below,
    // it is unrelated to the actual monitoring body data (getRealtimeMonitor /
    // getSchedulingDashboard below take no date params at all). Filtering by
    // "today" made confirmed plans dated on other days invisible in the
    // dropdown — the real bug this fixes. `page` is 0-based per backend
    // (mirrors scheduling/plans/list.vue which does `page - 1`).
    const response = await getSchedulingPlans(factoryId.value, {
      page: 0,
      size: 50
    });

    if (response.success && response.data) {
      todayPlans.value = response.data.content || [];
      // 默认选择第一个进行中的计划
      const inProgressPlan = todayPlans.value.find(p => p.status === 'in_progress' || p.status === 'confirmed');
      if (inProgressPlan) {
        selectedPlanId.value = inProgressPlan.id;
        await loadData();
      }
    } else if (response.success === false) {
      notify.error(response.message || '加载计划失败');
    }
  } catch (error: any) {
    console.error('加载计划失败:', error);
    if (!error?.actionHint) notify.error('加载计划列表失败');
  }
}

async function loadData(silent = false) {
  if (!factoryId.value) return;

  if (!silent) {
    loading.value = true;
  }

  try {
    let response;
    if (selectedPlanId.value) {
      response = await getRealtimeMonitor(factoryId.value, selectedPlanId.value);
    } else {
      response = await getSchedulingDashboard(factoryId.value);
    }

    if (response.success && response.data) {
      dashboard.value = response.data;
      updateCharts();
    }
    lastUpdated.value = new Date();
  } catch (error: any) {
    console.error('加载数据失败:', error);
    if (!silent) {
      if (!error?.actionHint) notify.error('加载数据失败');
    }
  } finally {
    loading.value = false;
  }
}

function initCharts() {
  if (progressContainer.value) {
    progressChart.value = echarts.init(progressContainer.value, 'cretas');
  }
  if (probabilityContainer.value) {
    probabilityChart.value = echarts.init(probabilityContainer.value, 'cretas');
  }

  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(handleResize);
    if (progressContainer.value) resizeObserver.observe(progressContainer.value);
    if (probabilityContainer.value) resizeObserver.observe(probabilityContainer.value);
  }
  window.addEventListener('resize', handleResize);
}

function updateCharts() {
  updateProgressChart();
  updateProbabilityChart();
}

function updateProgressChart() {
  if (!progressChart.value || !dashboard.value?.todaySchedules) return;

  // 没有完成率的行 (工作流批次) 不画: 画成 0% 会被当成「真的没进度」
  const { points, skipped } = progressChartPoints(dashboard.value.todaySchedules);
  const data = points.map(s => ({
    name: s.name,
    value: s.value,
    itemStyle: {
      color: s.status === 'completed' ? CS_TOKENS.success :
             s.status === 'in_progress' ? CS_TOKENS.warning :
             s.status === 'delayed' ? CS_TOKENS.danger : CS_TOKENS.primary
    }
  }));

  const option: echarts.EChartsOption = {
    title: {
      text: skipped > 0 ? `排程进度（${skipped} 条无完成率未画）` : '排程进度',
      left: 'center',
      textStyle: { fontSize: 14 }
    },
    tooltip: {
      trigger: 'axis',
      confine: true,
      axisPointer: { type: 'shadow' }
    },
    grid: {
      left: 100,
      right: 40,
      top: 40,
      bottom: 20
    },
    xAxis: {
      type: 'value',
      max: 100,
      axisLabel: { formatter: '{value}%' }
    },
    yAxis: {
      type: 'category',
      data: data.map(d => d.name),
      axisLabel: { width: 80, overflow: 'truncate' }
    },
    series: [{
      type: 'bar',
      data: data,
      barWidth: 20,
      label: {
        show: true,
        position: 'right',
        formatter: '{c}%'
      }
    }]
  };

  progressChart.value.setOption(option);

  // Update insight source: BAR (horizontal progress) → xDim:category (batch names), yMetric:pct
  progressChartData.value = {
    chartType: 'bar',
    title: '排程进度',
    meta: { xDim: 'category', yMetric: 'pct', aggregation: 'sum', domain: 'factory' },
    config: {
      xAxis: { data: data.map(d => d.name) },
      series: [{ type: 'bar', data: data.map(d => d.value) }],
    },
  };
}

function updateProbabilityChart() {
  if (!probabilityChart.value || !dashboard.value?.todaySchedules) return;

  // 没有预测概率的行 (工作流批次) 不画: 记成 0 会把概率分布拉低
  const { points, skipped } = probabilityChartPoints(dashboard.value.todaySchedules);
  const data = points.map(s => ({
    value: s.value,
    name: s.name,
    itemStyle: {
      color: (s.probability ?? 0) >= 0.9 ? CS_TOKENS.success :
             (s.probability ?? 0) >= 0.7 ? CS_TOKENS.warning :
             (s.probability ?? 0) >= 0.5 ? CS_TOKENS.danger : CS_TOKENS.muted
    }
  }));

  const option: echarts.EChartsOption = {
    title: {
      text: skipped > 0 ? `完成概率分布（${skipped} 条无预测未画）` : '完成概率分布',
      left: 'center',
      textStyle: { fontSize: 14 }
    },
    tooltip: {
      trigger: 'item',
      confine: true,
      formatter: '{b}: {c}%'
    },
    series: [{
      type: 'pie',
      radius: ['40%', '70%'],
      avoidLabelOverlap: false,
      label: {
        show: true,
        formatter: '{b}\n{c}%'
      },
      data: data
    }]
  };

  probabilityChart.value.setOption(option);

  // Update insight source: PIE → PROPORTION family
  probabilityChartData.value = {
    chartType: 'pie',
    title: '完成概率分布',
    meta: { xDim: 'category', yMetric: 'pct', aggregation: 'avg', domain: 'factory' },
    config: {
      series: [{
        type: 'pie',
        data: data.map(d => ({ name: d.name, value: d.value })),
      }],
    },
  };
}

function handlePlanChange() {
  loadData();
}

function getStatusColor(status: string) {
  const map: Record<string, string> = {
    pending: CS_TOKENS.muted,
    in_progress: CS_TOKENS.warning,
    completed: CS_TOKENS.success,
    delayed: CS_TOKENS.danger
  };
  return map[status] || CS_TOKENS.muted;
}

function getStatusTagType(status: string) {
  const map: Record<string, string> = {
    pending: 'info',
    in_progress: 'warning',
    completed: 'success',
    delayed: 'danger'
  };
  return map[status] || 'info';
}

function getStatusText(status: string) {
  const map: Record<string, string> = {
    pending: '待开始',
    in_progress: '进行中',
    completed: '已完成',
    delayed: '已延期'
  };
  return map[status] || status;
}

function formatTime(time?: string | null) {
  if (!time) return '-';
  return new Date(time).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
}

function formatProbability(prob: number) {
  if (prob === null || prob === undefined) return '-';
  return (prob * 100).toFixed(0) + '%';
}

function getProbabilityColor(prob: number) {
  if (prob >= 0.9) return CS_TOKENS.success;
  if (prob >= 0.7) return CS_TOKENS.warning;
  if (prob >= 0.5) return CS_TOKENS.danger;
  return CS_TOKENS.muted;
}
</script>

<template>
  <div class="realtime-monitor" :class="{ 'pointer-events-none opacity-60': loading }" :aria-busy="loading || undefined">
    <!-- 顶部控制栏 -->
    <div class="control-bar">
      <div class="bar-left">
        <h1>实时监控</h1>
        <CompatSelect
          v-model="selectedPlanId"
          placeholder="选择调度计划"
          style="width: 200px"
          @change="handlePlanChange"
        >
          <CompatOption
            v-for="plan in todayPlans"
            :key="plan.id"
            :label="`${plan.planDate} (${plan.status})`"
            :value="plan.id"
          />
        </CompatSelect>
      </div>
      <div class="bar-right">
        <span v-if="lastUpdated" class="last-updated">
          更新于 {{ formatTime(lastUpdated.toISOString()) }}
        </span>
        <CompatButton icon="i-lucide-refresh-cw" circle @click="loadData(false)" />
      </div>
    </div>

    <!-- 统计卡片 -->
    <div class="stats-row" v-if="dashboard">
      <UCard class="stat-card" :ui="{ body: 'p-5' }">
        <div class="stat-content">
          <CompatIcon class="stat-icon" style="color: var(--cs-primary)" icon="i-lucide-timer" />
          <div class="stat-info">
            <div class="stat-value">{{ dashboard.todaySchedules?.length || 0 }}</div>
            <div class="stat-label">今日排程</div>
          </div>
        </div>
      </UCard>
      <UCard class="stat-card" :ui="{ body: 'p-5' }">
        <div class="stat-content">
          <CompatIcon class="stat-icon" style="color: var(--cs-success)" icon="i-lucide-user" />
          <div class="stat-info">
            <div class="stat-value">{{ dashboard.workerStats?.checkedIn || 0 }}</div>
            <div class="stat-label">在岗工人</div>
          </div>
        </div>
      </UCard>
      <UCard class="stat-card" :ui="{ body: 'p-5' }">
        <div class="stat-content">
          <CompatIcon class="stat-icon" style="color: var(--cs-warning)" icon="i-lucide-trending-up" />
          <div class="stat-info">
            <div class="stat-value" :title="lineUtilization.title">
              {{ lineUtilization.value }}
            </div>
            <div class="stat-label">产线利用率</div>
            <div v-if="lineUtilization.hint" class="stat-hint">{{ lineUtilization.hint }}</div>
          </div>
        </div>
      </UCard>
      <UCard class="stat-card" :class="{ warning: dashboard.alerts?.length > 0 }" :ui="{ body: 'p-5' }">
        <div class="stat-content">
          <CompatIcon class="stat-icon" :style="{ color: dashboard.alerts?.length > 0 ? 'var(--cs-danger)' : 'var(--cs-info)' }" icon="i-lucide-triangle-alert" />
          <div class="stat-info">
            <div class="stat-value">{{ dashboard.alerts?.length || 0 }}</div>
            <div class="stat-label">活跃告警</div>
          </div>
        </div>
      </UCard>
    </div>

    <!-- 图表区域 -->
    <div class="charts-row">
      <UCard class="chart-card" :ui="{ body: 'p-4' }">
        <div ref="progressContainer" class="chart-container"></div>
        <!-- BAR progress → RANKING insight (canViewFinance:false, no finance metrics) -->
        <ChartInsight :insight="progressInsight" :loading="progressInsightLoading" depth="concise" />
      </UCard>
      <UCard class="chart-card" :ui="{ body: 'p-4' }">
        <div ref="probabilityContainer" class="chart-container"></div>
        <!-- PIE probability → PROPORTION insight -->
        <ChartInsight :insight="probabilityInsight" :loading="probabilityInsightLoading" depth="concise" />
      </UCard>
    </div>

    <!-- 排程详情 -->
    <UCard class="schedule-detail-card" :ui="{ header: 'border-b border-[#3a3f5c] text-white' }">
      <template #header>
        <span>排程详情</span>
      </template>
      <div class="schedule-grid" v-if="dashboard?.todaySchedules?.length">
        <div
          v-for="schedule in dashboard.todaySchedules"
          :key="schedule.id"
          class="schedule-tile"
          :style="{ borderLeftColor: getStatusColor(schedule.status) }"
        >
          <div class="tile-header">
            <span class="batch-number">{{ schedule.batchNumber }}</span>
            <CompatTag :type="getStatusTagType(schedule.status)" size="small" effect="dark">
              {{ getStatusText(schedule.status) }}
            </CompatTag>
          </div>
          <div class="tile-line">
            {{ schedule.productionLineName || '未指定产线' }}
            <CompatTag v-if="schedule.source === 'WORKFLOW_BATCH'" size="small" type="info">工作流批次</CompatTag>
          </div>
          <div class="tile-time">
            {{ formatTime(schedule.plannedStartTime || schedule.actualStartTime) }} - {{ formatTime(schedule.plannedEndTime) }}
          </div>
          <div v-if="schedule.targetQuantity != null" class="tile-progress">
            <CompatProgress
              class="flex-1"
              :percentage="schedule.completionRate || 0"
              :stroke-width="8"
              :show-text="false"
            />
            <span class="progress-text">{{ schedule.completedQuantity || 0 }}/{{ schedule.targetQuantity }}</span>
          </div>
          <div class="tile-footer">
            <div class="probability" :style="{ color: getProbabilityColor(schedule.predictedCompletionProb) }">
              {{ formatProbability(schedule.predictedCompletionProb) }}
            </div>
            <div class="workers">
              <CompatIcon icon="i-lucide-user" />
              {{ formatWorkerCount(schedule.assignedWorkerCount) }}
            </div>
          </div>
        </div>
      </div>
      <ListEmptyExplain empty-title="当前没有进行中的排程" empty-hint="生产订单排程并下达到产线后，这里实时显示各产线的排程与人员；没有排程说明产线暂未安排生产。" />
    </UCard>

    <!-- 告警列表 -->
    <UCard class="alerts-card" v-if="dashboard?.alerts?.length" :ui="{ header: 'border-b border-[#3a3f5c] text-white' }">
      <template #header>
        <div class="card-header">
          <span>活跃告警</span>
          <CompatTag type="danger">{{ dashboard.alerts.length }}</CompatTag>
        </div>
      </template>
      <div class="alert-list">
        <div
          v-for="alert in dashboard.alerts"
          :key="alert.id"
          class="alert-item"
          :class="alert.severity"
        >
          <CompatIcon class="alert-icon" icon="i-lucide-triangle-alert" />
          <div class="alert-content">
            <div class="alert-message">{{ alert.message }}</div>
            <div class="alert-action" v-if="alert.suggestedAction">{{ alert.suggestedAction }}</div>
          </div>
          <div class="alert-time">{{ formatTime(alert.createdAt) }}</div>
        </div>
      </div>
    </UCard>
  </div>
</template>

<style lang="scss" scoped>
.realtime-monitor {
  padding: 20px;
  background: #1a1a2e;
  min-height: 100vh;
  color: #fff;
}

.control-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;

  .bar-left {
    display: flex;
    align-items: center;
    gap: 16px;

    h1 {
      font-size: 24px;
      font-weight: 600;
      margin: 0;
    }
  }

  .bar-right {
    display: flex;
    align-items: center;
    gap: 16px;

    .last-updated {
      font-size: 12px;
      color: #a8b3cf;
    }
  }
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 20px;
  margin-bottom: 20px;
}

.stat-card {
  background: var(--cs-surface);
  border: none;

  &.warning {
    animation: pulse 2s infinite;
  }
}

.stat-content {
  display: flex;
  align-items: center;
  gap: 16px;

  .stat-icon {
    font-size: 40px;
  }

  .stat-info {
    .stat-value {
      font-size: 32px;
      font-weight: 700;
      color: var(--cs-text);
    }

    .stat-label {
      font-size: 12px;
      color: var(--cs-muted);
    }

    .stat-hint {
      margin-top: 4px;
      font-size: 12px;
      color: var(--cs-warning);
    }
  }
}

@keyframes pulse {
  0%, 100% {
    box-shadow: 0 0 0 0 color-mix(in srgb, var(--cs-danger) 40%, transparent);
  }
  50% {
    box-shadow: 0 0 0 10px color-mix(in srgb, var(--cs-danger) 0%, transparent);
  }
}

.charts-row {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 20px;
  margin-bottom: 20px;
}

.chart-card {
  background: #16213e;
  border: none;
}

.chart-container {
  height: 300px;
}

.schedule-detail-card {
  background: #16213e;
  border: none;
  margin-bottom: 20px;
}

.schedule-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
}

.schedule-tile {
  background: #1f2940;
  border-radius: 8px;
  padding: 16px;
  border-left: 4px solid;

  .tile-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 8px;

    .batch-number {
      font-weight: 600;
      font-size: 16px;
    }
  }

  .tile-line {
    font-size: 14px;
    color: #a8b3cf;
    margin-bottom: 4px;
  }

  .tile-time {
    font-size: 12px;
    color: #8c99b8;
    margin-bottom: 12px;
  }

  .tile-progress {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 12px;

    .progress-text {
      font-size: 12px;
      color: #a8b3cf;
    }
  }

  .tile-footer {
    display: flex;
    justify-content: space-between;
    align-items: center;

    .probability {
      font-size: 20px;
      font-weight: 700;
    }

    .workers {
      display: flex;
      align-items: center;
      gap: 4px;
      font-size: 14px;
      color: #a8b3cf;
    }
  }
}

.alerts-card {
  background: #16213e;
  border: none;

  .card-header {
    display: flex;
    align-items: center;
    gap: 8px;
  }
}

.alert-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.alert-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px;
  background: #1f2940;
  border-radius: 8px;
  border-left: 4px solid;

  &.critical {
    border-left-color: var(--cs-danger);
  }

  &.warning {
    border-left-color: var(--cs-warning);
  }

  &.info {
    border-left-color: var(--cs-primary);
  }

  .alert-icon {
    font-size: 20px;
    color: var(--cs-danger);
  }

  .alert-content {
    flex: 1;

    .alert-message {
      font-size: 14px;
      color: #fff;
      margin-bottom: 4px;
    }

    .alert-action {
      font-size: 12px;
      color: var(--cs-warning);
    }
  }

  .alert-time {
    font-size: 12px;
    color: #8c99b8;
  }
}
</style>
