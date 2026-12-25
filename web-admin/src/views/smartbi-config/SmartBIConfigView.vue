<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import {
  CompatAlert,
  CompatButton,
  CompatCol,
  CompatEmpty,
  CompatIcon,
  CompatInputNumber,
  CompatRow,
  CompatStatistic,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTabPane,
  CompatTabs,
  CompatTag,
} from '@/components/compat';
import { useFinanceFeedback } from '@/views/finance/financeFeedback';
import {
  getThresholds,
  updateThreshold,
  type ThresholdConfig
} from '@/api/smartbi-config';

const router = useRouter();
const route = useRoute();
const authStore = useAuthStore();
const { notify } = useFinanceFeedback();
const factoryId = computed(() => authStore.factoryId);

// 当前选中的 Tab
const activeTab = ref('overview');

// 阈值配置数据
const thresholdLoading = ref(false);
const thresholdList = ref<ThresholdConfig[]>([]);
const thresholdSavingIds = ref(new Set<number>());

// 根据路由参数设置初始 Tab
onMounted(() => {
  if (route.query.tab) {
    activeTab.value = route.query.tab as string;
  }
  loadThresholds();
});

// 监听 Tab 变化，更新 URL
watch(activeTab, (newTab) => {
  router.replace({ query: { ...route.query, tab: newTab } });
});

// 跳转到子页面
function goToPage(page: string) {
  router.push(`/system/smartbi-config/${page}`);
}

// 加载阈值配置
async function loadThresholds() {
  thresholdLoading.value = true;
  try {
    const response = await getThresholds();
    if (response.success && response.data) {
      const data = response.data;
      thresholdList.value = Array.isArray(data)
        ? data
        : (data && typeof data === 'object' && 'content' in data)
          ? (data as { content: ThresholdConfig[] }).content
          : [];
    } else if (response.success === false) {
      notify.error(response.message || '加载阈值配置失败');
    }
  } catch (error) {
    console.error('加载阈值配置失败:', error);
    notify.error('加载阈值配置失败');
  } finally {
    thresholdLoading.value = false;
  }
}

// 保存单个阈值
async function saveThreshold(row: ThresholdConfig) {
  thresholdSavingIds.value.add(row.id);
  try {
    // Issue #279: send FULL row to avoid partial-PUT corrupting comparisonOperator.
    // BE entity has @Builder.Default `comparisonOperator = "GT"`; if FE omits the
    // field on partial PUT, Jackson's no-arg constructor leaves it at "GT" and
    // overwrites existing values (e.g. legacy "LESS_THAN" -> "GT").
    const response = await updateThreshold(row.id, {
      warningValue: row.warningValue,
      criticalValue: row.criticalValue,
      comparisonOperator: row.comparisonOperator,
      isActive: row.isActive
    });
    if (response.success) {
      notify.success('阈值已更新');
    } else {
      notify.error(response.message || '保存失败');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast for ApiError.
    console.error('保存阈值失败:', error);
  } finally {
    thresholdSavingIds.value.delete(row.id);
  }
}

// 统计信息
const stats = computed(() => {
  return {
    activeThresholds: thresholdList.value.filter(t => t.isActive).length,
    totalThresholds: thresholdList.value.length
  };
});

// 比较操作符显示 (Issue #279: 兼容短/长枚举形式)
// 短形式: GT/LT/GTE/LTE/EQ (entity @Column 注释定义)
// 长形式: GREATER_THAN/LESS_THAN/... (DB 历史 seed 数据)
function getOperatorText(op?: string) {
  switch (op) {
    case 'GT':
    case 'GREATER_THAN':
      return '大于';
    case 'GTE':
    case 'GREATER_THAN_OR_EQUAL':
      return '大于等于';
    case 'LT':
    case 'LESS_THAN':
      return '小于';
    case 'LTE':
    case 'LESS_THAN_OR_EQUAL':
      return '小于等于';
    case 'EQ':
    case 'EQUAL':
      return '等于';
    default:
      return op || '-';
  }
}

function getOperatorType(op?: string) {
  // GT-family (越大越严重) 标 danger; LT-family 标 warning; EQ 标 info
  if (!op) return 'info';
  if (op === 'GT' || op === 'GTE' || op === 'GREATER_THAN' || op === 'GREATER_THAN_OR_EQUAL') {
    return 'danger';
  }
  if (op === 'LT' || op === 'LTE' || op === 'LESS_THAN' || op === 'LESS_THAN_OR_EQUAL') {
    return 'warning';
  }
  return 'info';
}
</script>

<template>
  <div class="page-wrapper">
    <UCard class="page-card">
      <template #header>
        <div class="card-header">
          <span class="page-title">SmartBI 配置管理</span>
          <span class="page-subtitle">管理数据源、图表模板和分析配置</span>
        </div>
      </template>

      <CompatTabs v-model="activeTab" class="config-tabs">
        <!-- 概览 Tab -->
        <CompatTabPane name="overview">
          <template #label>
            <span class="tab-label">
              <CompatIcon icon="i-lucide-settings" />
              配置概览
            </span>
          </template>

          <div class="overview-section">
            <!-- 快捷入口卡片 -->
            <CompatRow :gutter="20" class="quick-actions">
              <CompatCol :span="8">
                <UCard class="action-card" @click="goToPage('data-sources')">
                  <div class="action-content">
                    <CompatIcon class="action-icon" :size="40" icon="i-lucide-plug" />
                    <div class="action-info">
                      <h3>数据源配置</h3>
                      <p>管理 SmartBI 数据源连接</p>
                    </div>
                  </div>
                  <CompatButton type="primary" link class="action-btn">
                    进入管理 &gt;
                  </CompatButton>
                </UCard>
              </CompatCol>
              <CompatCol :span="8">
                <UCard class="action-card" @click="goToPage('chart-templates')">
                  <div class="action-content">
                    <CompatIcon class="action-icon" :size="40" icon="i-lucide-pie-chart" />
                    <div class="action-info">
                      <h3>图表模板</h3>
                      <p>配置可视化图表模板</p>
                    </div>
                  </div>
                  <CompatButton type="primary" link class="action-btn">
                    进入管理 &gt;
                  </CompatButton>
                </UCard>
              </CompatCol>
              <CompatCol :span="8">
                <UCard class="action-card action-card-disabled">
                  <div class="action-content">
                    <CompatIcon class="action-icon" :size="40" icon="i-lucide-layers" />
                    <div class="action-info">
                      <h3>计算公式</h3>
                      <p>定义业务指标计算公式</p>
                    </div>
                  </div>
                  <CompatTag size="small" type="info">即将推出</CompatTag>
                </UCard>
              </CompatCol>
            </CompatRow>

            <!-- 配置统计 -->
            <UCard class="stats-card">
              <template #header>
                <span>配置状态</span>
              </template>
              <CompatRow :gutter="20">
                <CompatCol :span="6">
                  <CompatStatistic title="活跃阈值规则" :value="stats.activeThresholds">
                    <template #suffix>
                      <span class="stat-suffix">/ {{ stats.totalThresholds }}</span>
                    </template>
                  </CompatStatistic>
                </CompatCol>
                <CompatCol :span="6">
                  <CompatStatistic title="数据源数量" value="-">
                    <template #suffix>
                      <span class="stat-suffix">个</span>
                    </template>
                  </CompatStatistic>
                </CompatCol>
                <CompatCol :span="6">
                  <CompatStatistic title="图表模板" value="-">
                    <template #suffix>
                      <span class="stat-suffix">个</span>
                    </template>
                  </CompatStatistic>
                </CompatCol>
                <CompatCol :span="6">
                  <CompatStatistic title="自定义公式" value="-">
                    <template #suffix>
                      <span class="stat-suffix">个</span>
                    </template>
                  </CompatStatistic>
                </CompatCol>
              </CompatRow>
            </UCard>
          </div>
        </CompatTabPane>

        <!-- 阈值配置 Tab -->
        <CompatTabPane name="thresholds">
          <template #label>
            <span class="tab-label">
              <CompatIcon icon="i-lucide-gauge" />
              阈值配置
            </span>
          </template>

          <div class="threshold-section">
            <CompatAlert
              type="info"
              :closable="false"
              show-icon
              style="margin-bottom: 20px"
            >
              <template #title>
                阈值配置用于设置 SmartBI 分析中的预警规则。当指标超过阈值时，系统会自动生成预警提示。
              </template>
            </CompatAlert>

            <CompatTable :data="thresholdList" :loading="thresholdLoading" border stripe empty-text="暂无阈值配置">
              <CompatTableColumn prop="metricCode" label="指标代码" width="150">
                <template #default="{ row }">
                  <code class="metric-code">{{ row.metricCode }}</code>
                </template>
              </CompatTableColumn>
              <CompatTableColumn prop="metricName" label="指标名称" width="180" />
              <CompatTableColumn prop="comparisonOperator" label="比较操作" width="120" align="center">
                <template #default="{ row }">
                  <CompatTag :type="getOperatorType(row.comparisonOperator)" size="small">
                    {{ getOperatorText(row.comparisonOperator) }}
                  </CompatTag>
                </template>
              </CompatTableColumn>
              <CompatTableColumn label="警告阈值" width="150" align="center">
                <template #default="{ row }">
                  <CompatInputNumber
                    v-model="row.warningValue"
                    :min="0"
                    :precision="2"
                    size="small"
                    controls-position="right"
                    style="width: 120px"
                  />
                </template>
              </CompatTableColumn>
              <CompatTableColumn label="严重阈值" width="150" align="center">
                <template #default="{ row }">
                  <CompatInputNumber
                    v-model="row.criticalValue"
                    :min="0"
                    :precision="2"
                    size="small"
                    controls-position="right"
                    style="width: 120px"
                  />
                </template>
              </CompatTableColumn>
              <CompatTableColumn prop="unit" label="单位" width="80" align="center">
                <template #default="{ row }">
                  {{ row.unit || '-' }}
                </template>
              </CompatTableColumn>
              <CompatTableColumn prop="isActive" label="状态" width="80" align="center">
                <template #default="{ row }">
                  <CompatSwitch
                    v-model="row.isActive"
                    @change="saveThreshold(row)"
                  />
                </template>
              </CompatTableColumn>
              <CompatTableColumn label="操作" width="100" align="center" fixed="right">
                <template #default="{ row }">
                  <CompatButton
                    type="primary"
                    link
                    :loading="thresholdSavingIds.has(row.id)"
                    @click="saveThreshold(row)"
                  >
                    保存
                  </CompatButton>
                </template>
              </CompatTableColumn>
            </CompatTable>

            <div v-if="thresholdList.length === 0 && !thresholdLoading" class="empty-state">
              <CompatEmpty description="暂无阈值配置" />
            </div>
          </div>
        </CompatTabPane>
      </CompatTabs>
    </UCard>
  </div>
</template>

<style lang="scss" scoped>
.page-wrapper {
  height: 100%;
  width: 100%;
  padding: 20px;
  box-sizing: border-box;
}

.page-card {
  height: 100%;
  display: flex;
  flex-direction: column;

  :deep(.el-card__header) {
    padding: 16px 20px;
    border-bottom: 1px solid var(--cs-border);
  }

  :deep(.el-card__body) {
    flex: 1;
    display: flex;
    flex-direction: column;
    padding: 0;
    overflow: hidden;
  }
}

.card-header {
  display: flex;
  align-items: baseline;
  gap: 12px;

  .page-title {
    font-size: 18px;
    font-weight: 600;
    color: var(--text-color-primary, #303133);
  }

  .page-subtitle {
    font-size: 14px;
    color: var(--cs-muted);
  }
}

.config-tabs {
  flex: 1;
  display: flex;
  flex-direction: column;

  :deep(.el-tabs__header) {
    padding: 0 20px;
    margin-bottom: 0;
    background: var(--cs-surface-subtle);
    border-bottom: 1px solid var(--cs-border);
  }

  :deep(.el-tabs__content) {
    flex: 1;
    padding: 20px;
    overflow: auto;
  }
}

.tab-label {
  display: flex;
  align-items: center;
  gap: 6px;
}

// 概览部分
.overview-section {
  .quick-actions {
    margin-bottom: 24px;
  }

  .action-card {
    cursor: pointer;
    transition: all 0.3s;
    height: 160px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;

    &:hover {
      transform: translateY(-4px);
      box-shadow: 0 4px 16px rgba(0, 0, 0, 0.1);
    }

    &.action-card-disabled {
      cursor: not-allowed;
      opacity: 0.7;

      &:hover {
        transform: none;
        box-shadow: none;
      }
    }

    :deep(.el-card__body) {
      height: 100%;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: 20px;
    }

    .action-content {
      display: flex;
      gap: 16px;
      align-items: flex-start;
    }

    .action-icon {
      color: var(--el-color-primary);
      flex-shrink: 0;
    }

    .action-info {
      h3 {
        margin: 0 0 8px;
        font-size: 16px;
        font-weight: 600;
        color: var(--text-color-primary);
      }

      p {
        margin: 0;
        font-size: 13px;
        color: var(--text-color-secondary);
      }
    }

    .action-btn {
      align-self: flex-end;
    }
  }

  .stats-card {
    :deep(.el-card__header) {
      padding: 12px 20px;
      font-weight: 600;
    }

    :deep(.el-card__body) {
      padding: 20px;
    }

    .stat-suffix {
      font-size: 14px;
      color: var(--text-color-secondary);
    }
  }
}

// 阈值部分
.threshold-section {
  .metric-code {
    background-color: #f5f5f5;
    padding: 2px 6px;
    border-radius: 4px;
    font-family: 'Consolas', 'Monaco', monospace;
    font-size: 12px;
  }

  .empty-state {
    padding: 40px 0;
  }
}
</style>
