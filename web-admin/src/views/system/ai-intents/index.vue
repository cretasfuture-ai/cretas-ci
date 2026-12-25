<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import {
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDivider,
  CompatDrawer,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatSelect,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import { handleCatchError } from '@/utils/errorToast';
import { getIntentList, getIntentCategories, toggleIntentActive, type AIIntentConfig } from '@/api/intent';

const { notify } = useSystemFeedback();
const authStore = useAuthStore();
const factoryId = computed(() => authStore.factoryId);

const loading = ref(false);
const tableData = ref<AIIntentConfig[]>([]);
const categories = ref<string[]>([]);

// 搜索表单
const searchForm = ref({
  keyword: '',
  category: '',
  sensitivityLevel: '',
  isActive: '' as '' | 'true' | 'false'
});

// 详情抽屉
const drawerVisible = ref(false);
const selectedIntent = ref<AIIntentConfig | null>(null);

// ============ 初始化 ============
onMounted(() => {
  loadCategories();
  loadData();
});

// ============ 数据加载 ============
async function loadData() {
  if (!factoryId.value) return;

  loading.value = true;
  try {
    const params: Record<string, unknown> = {};
    if (searchForm.value.keyword) params.keyword = searchForm.value.keyword;
    if (searchForm.value.category) params.category = searchForm.value.category;
    if (searchForm.value.sensitivityLevel) params.sensitivityLevel = searchForm.value.sensitivityLevel;
    if (searchForm.value.isActive !== '') params.isActive = searchForm.value.isActive === 'true';

    const response = await getIntentList(factoryId.value, params);
    if (response.success && response.data) {
      tableData.value = response.data;
    } else if (response.success === false) {
      notify.error(response.message || '加载数据失败');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast for ApiError.
    console.error('加载失败:', error);
  } finally {
    loading.value = false;
  }
}

async function loadCategories() {
  if (!factoryId.value) return;
  try {
    const response = await getIntentCategories(factoryId.value);
    if (response.success && response.data) {
      categories.value = response.data;
    } else if (response.success === false) {
      notify.error(response.message || '加载分类失败');
    }
  } catch (error) {
    // UX polish (2026-05-20): interceptor handles 4xx/5xx with backend message;
    // fallback only for network errors (避免双 toast).
    console.error('加载分类失败:', error);
    handleCatchError(error, '加载分类失败');
  }
}

// ============ 搜索操作 ============
function handleSearch() {
  loadData();
}

function handleReset() {
  searchForm.value = { keyword: '', category: '', sensitivityLevel: '', isActive: '' };
  handleSearch();
}

// ============ 状态切换 ============
async function handleToggleActive(row: AIIntentConfig) {
  if (!factoryId.value) return;

  try {
    const response = await toggleIntentActive(factoryId.value, row.intentCode, !row.isActive);
    if (response.success) {
      row.isActive = !row.isActive;
      notify.success(`已${row.isActive ? '启用' : '禁用'} ${row.intentName}`);
    } else {
      notify.error(response.message || '操作失败');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast; this is debug-only log.
    console.error('切换状态失败:', error);
  }
}

// ============ 详情抽屉 ============
function showDetail(row: AIIntentConfig) {
  selectedIntent.value = row;
  drawerVisible.value = true;
}

// ============ 辅助方法 ============
const sensitivityOptions = [
  { value: 'LOW', label: '低', type: 'success' },
  { value: 'MEDIUM', label: '中', type: 'warning' },
  { value: 'HIGH', label: '高', type: 'danger' },
  { value: 'CRITICAL', label: '关键', type: '' }
];

function getSensitivityType(level: string): string {
  const option = sensitivityOptions.find(o => o.value === level);
  return option?.type || 'info';
}

function getSensitivityLabel(level: string): string {
  const option = sensitivityOptions.find(o => o.value === level);
  return option?.label || level;
}

function getCategoryType(category: string): string {
  const map: Record<string, string> = {
    'ANALYSIS': 'primary',
    'DATA_OP': 'warning',
    'FORM': 'success',
    'SCHEDULE': 'info',
    'SYSTEM': 'danger',
    'MATERIAL': '',
    'QUALITY': 'success',
    'SHIPMENT': 'warning',
    'USER': 'primary',
    'CONFIG': 'info',
    'PROCESSING': 'warning',
    'SCALE': '',
    'META': 'danger'
  };
  return map[category] || 'info';
}

function parseJsonArray(jsonStr?: string): string[] {
  if (!jsonStr) return [];
  try {
    return JSON.parse(jsonStr);
  } catch {
    return [];
  }
}

function formatDate(dateStr?: string): string {
  if (!dateStr) return '-';
  return new Date(dateStr).toLocaleString('zh-CN');
}
</script>

<template>
  <div class="page-container">
    <!-- 搜索栏 -->
    <UCard class="search-card">
      <CompatForm :model="searchForm" inline>
        <CompatFormItem label="关键词">
          <CompatInput
            v-model="searchForm.keyword"
            placeholder="意图代码/名称"
            clearable
            style="width: 200px"
          />
        </CompatFormItem>
        <CompatFormItem label="分类">
          <CompatSelect v-model="searchForm.category" placeholder="全部分类" clearable style="width: 150px">
            <CompatOption
              v-for="cat in categories"
              :key="cat"
              :label="cat"
              :value="cat"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="敏感度">
          <CompatSelect v-model="searchForm.sensitivityLevel" placeholder="全部" clearable style="width: 120px">
            <CompatOption
              v-for="option in sensitivityOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="状态">
          <CompatSelect v-model="searchForm.isActive" placeholder="全部" clearable style="width: 100px">
            <CompatOption label="启用" value="true" />
            <CompatOption label="禁用" value="false" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem>
          <CompatButton type="primary" icon="i-lucide-search" @click="handleSearch">搜索</CompatButton>
          <CompatButton icon="i-lucide-refresh-cw" @click="handleReset">重置</CompatButton>
        </CompatFormItem>
      </CompatForm>
    </UCard>

    <!-- 数据表格 -->
    <UCard>
      <template #header>
        <div class="card-header">
          <span>AI意图配置</span>
          <span class="header-tip">共 {{ tableData.length }} 个意图</span>
        </div>
      </template>

      <CompatTable :data="tableData" :loading="loading" empty-text="暂无数据" stripe border>
        <CompatTableColumn prop="intentCode" label="意图代码" width="200" show-overflow-tooltip />
        <CompatTableColumn prop="intentName" label="意图名称" width="150" />
        <CompatTableColumn prop="intentCategory" label="分类" width="120" align="center">
          <template #default="{ row }">
            <CompatTag :type="getCategoryType(row.intentCategory)" size="small">
              {{ row.intentCategory }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="sensitivityLevel" label="敏感度" width="100" align="center">
          <template #default="{ row }">
            <CompatTag
              :type="getSensitivityType(row.sensitivityLevel)"
              :class="{ 'critical-tag': row.sensitivityLevel === 'CRITICAL' }"
              size="small"
            >
              {{ getSensitivityLabel(row.sensitivityLevel) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="quotaCost" label="配额消耗" width="90" align="center" />
        <CompatTableColumn prop="priority" label="优先级" width="80" align="center" />
        <CompatTableColumn prop="semanticPath" label="语义路径" width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="semantic-path">{{ row.semanticPath || '-' }}</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="isActive" label="状态" width="80" align="center">
          <template #default="{ row }">
            <CompatSwitch
              :model-value="row.isActive"
              @change="handleToggleActive(row)"
            />
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="100" fixed="right" align="center">
          <template #default="{ row }">
            <CompatButton type="primary" link icon="i-lucide-eye" @click="showDetail(row)">
              详情
            </CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <!-- 详情抽屉 -->
    <CompatDrawer
      v-model="drawerVisible"
      :title="selectedIntent?.intentName || '意图详情'"
      size="500px"
    >
      <template v-if="selectedIntent">
        <CompatDescriptions :column="1" border>
          <CompatDescriptionsItem label="意图代码">
            <code>{{ selectedIntent.intentCode }}</code>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="意图名称">
            {{ selectedIntent.intentName }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="分类">
            <CompatTag :type="getCategoryType(selectedIntent.intentCategory)" size="small">
              {{ selectedIntent.intentCategory }}
            </CompatTag>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="敏感度">
            <CompatTag
              :type="getSensitivityType(selectedIntent.sensitivityLevel)"
              :class="{ 'critical-tag': selectedIntent.sensitivityLevel === 'CRITICAL' }"
              size="small"
            >
              {{ getSensitivityLabel(selectedIntent.sensitivityLevel) }}
            </CompatTag>
            <span v-if="selectedIntent.requiresApproval" class="approval-badge">需审批</span>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="语义路径">
            <span class="semantic-path">
              {{ selectedIntent.semanticDomain }}.{{ selectedIntent.semanticAction }}.{{ selectedIntent.semanticObject }}
            </span>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="配额消耗">
            {{ selectedIntent.quotaCost }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="优先级">
            {{ selectedIntent.priority }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="Tool 名称">
            <code v-if="selectedIntent.toolName">{{ selectedIntent.toolName }}</code>
            <span v-else class="text-muted">-</span>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="描述">
            {{ selectedIntent.description || '-' }}
          </CompatDescriptionsItem>
        </CompatDescriptions>

        <CompatDivider>关键词</CompatDivider>
        <div class="keywords-section">
          <CompatTag
            v-for="kw in parseJsonArray(selectedIntent.keywords)"
            :key="kw"
            class="keyword-tag"
            size="small"
          >
            {{ kw }}
          </CompatTag>
          <span v-if="!parseJsonArray(selectedIntent.keywords).length" class="text-muted">无</span>
        </div>

        <CompatDivider>负向关键词</CompatDivider>
        <div class="keywords-section">
          <CompatTag
            v-for="kw in parseJsonArray(selectedIntent.negativeKeywords)"
            :key="kw"
            type="danger"
            class="keyword-tag"
            size="small"
          >
            {{ kw }}
          </CompatTag>
          <span v-if="!parseJsonArray(selectedIntent.negativeKeywords).length" class="text-muted">无</span>
        </div>

        <CompatDivider>允许的角色</CompatDivider>
        <div class="keywords-section">
          <CompatTag
            v-for="role in parseJsonArray(selectedIntent.requiredRoles)"
            :key="role"
            type="info"
            class="keyword-tag"
            size="small"
          >
            {{ role }}
          </CompatTag>
          <span v-if="!parseJsonArray(selectedIntent.requiredRoles).length" class="text-muted">所有角色</span>
        </div>

        <CompatDivider>其他信息</CompatDivider>
        <CompatDescriptions :column="1" border size="small">
          <CompatDescriptionsItem label="版本">
            v{{ selectedIntent.configVersion }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="创建时间">
            {{ formatDate(selectedIntent.createdAt) }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="更新时间">
            {{ formatDate(selectedIntent.updatedAt) }}
          </CompatDescriptionsItem>
        </CompatDescriptions>
      </template>
    </CompatDrawer>
  </div>
</template>

<style lang="scss" scoped>
.page-container {
  padding: 20px;
}

.search-card {
  margin-bottom: 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;

  .header-tip {
    font-size: 14px;
    color: var(--cs-muted);
  }
}

.semantic-path {
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: 12px;
  color: #606266;
}

.critical-tag {
  background-color: #722ed1;
  border-color: #722ed1;
  color: white;
}

.approval-badge {
  margin-left: 8px;
  padding: 2px 6px;
  background-color: #fff1f0;
  color: #f5222d;
  border-radius: 4px;
  font-size: 12px;
}

.keywords-section {
  min-height: 32px;

  .keyword-tag {
    margin: 4px;
  }
}

.text-muted {
  color: var(--cs-muted);
  font-size: 13px;
}

code {
  background-color: var(--cs-surface-subtle);
  padding: 2px 6px;
  border-radius: 4px;
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: 13px;
}
</style>
