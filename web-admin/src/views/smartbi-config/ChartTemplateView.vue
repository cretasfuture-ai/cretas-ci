<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import {
  CompatAlert,
  CompatButton,
  CompatCol,
  CompatDialog,
  CompatDivider,
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatPagination,
  CompatRow,
  CompatSelect,
  CompatSkeleton,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useFinanceFeedback } from '@/views/finance/financeFeedback';
import {
  getChartTemplates,
  createChartTemplate,
  updateChartTemplate,
  deleteChartTemplate,
  type ChartTemplate
} from '@/api/smartbi-config';
// Issue #336 fix: previewChart removed (BE has no /preview endpoint). Local
// preview shows the chartOptions JSON only, no server round-trip.
// getDataSources also removed — old form had a 数据源 picker bound to
// dataSourceId field which doesn't exist on BE entity (Jackson silent-drop).

const router = useRouter();
const authStore = useAuthStore();
const { notify, confirmBox } = useFinanceFeedback();
const factoryId = computed(() => authStore.factoryId);

// 数据状态
const loading = ref(false);
const tableData = ref<ChartTemplate[]>([]);
const pagination = ref({ page: 1, size: 10, total: 0 });

// 搜索表单
const searchForm = ref({
  keyword: '',
  type: '',
  category: '',
  isActive: '' as '' | 'true' | 'false'
});

// 编辑对话框
// Issue #336 fix: field names aligned with BE SmartBiChartTemplate entity.
// Pre-fix used name/code/type/configJson — Jackson silent-dropped all 4 on POST/PUT.
const dialogVisible = ref(false);
const dialogTitle = ref('');
const dialogLoading = ref(false);
const formRef = ref();
const editForm = ref<Partial<ChartTemplate>>({
  templateName: '',
  templateCode: '',
  chartType: 'LINE',
  category: '',
  description: '',
  chartOptions: '',
  isActive: true
});

// 预览对话框
const previewVisible = ref(false);
const previewLoading = ref(false);
const previewData = ref<unknown>(null);

// 图表类型选项
const chartTypeOptions = [
  { value: 'LINE', label: '折线图', icon: 'TrendCharts' },
  { value: 'BAR', label: '柱状图', icon: 'Histogram' },
  { value: 'PIE', label: '饼图', icon: 'PieChart' },
  { value: 'GAUGE', label: '仪表盘', icon: 'Odometer' },
  { value: 'HEATMAP', label: '热力图', icon: 'Grid' },
  { value: 'MAP', label: '地图', icon: 'MapLocation' },
  { value: 'RANKING', label: '排行榜', icon: 'Sort' },
  { value: 'KPI', label: 'KPI卡片', icon: 'DataBoard' },
  { value: 'COMBINED', label: '组合图', icon: 'Files' }
];

// 分类选项
const categoryOptions = [
  { value: 'SALES', label: '销售分析' },
  { value: 'FINANCE', label: '财务分析' },
  { value: 'PRODUCTION', label: '生产分析' },
  { value: 'WAREHOUSE', label: '仓储分析' },
  { value: 'QUALITY', label: '质量分析' },
  { value: 'HR', label: '人力资源' },
  { value: 'DASHBOARD', label: '驾驶舱' },
  { value: 'OTHER', label: '其他' }
];

// 表单验证规则 (Issue #336: rule keys must match field names on BE entity)
const formRules = {
  templateName: [
    { required: true, message: '请输入模板名称', trigger: 'blur' },
    { max: 50, message: '名称不能超过50个字符', trigger: 'blur' }
  ],
  templateCode: [
    { required: true, message: '请输入模板代码', trigger: 'blur' },
    { pattern: /^[A-Za-z][A-Za-z0-9_]*$/, message: '代码必须以字母开头，只能包含字母、数字和下划线', trigger: 'blur' }
  ],
  chartType: [
    { required: true, message: '请选择图表类型', trigger: 'change' }
  ],
  category: [
    { required: true, message: '请选择分类', trigger: 'change' }
  ]
};

// ============ 初始化 ============
onMounted(() => {
  loadData();
});

// ============ 数据加载 ============
// Issue #336 fix: BE GET /chart-templates only accepts {category, chartType} —
// returns un-paginated List<>. Keyword + isActive + pagination apply client-side.
async function loadData() {
  loading.value = true;
  try {
    const params: { category?: string; chartType?: string } = {};
    if (searchForm.value.type) params.chartType = searchForm.value.type;
    if (searchForm.value.category) params.category = searchForm.value.category;

    const response = await getChartTemplates(params);
    if (response.success && response.data) {
      let all = response.data;
      // Client-side keyword filter (BE doesn't accept keyword param).
      if (searchForm.value.keyword) {
        const kw = searchForm.value.keyword.toLowerCase();
        all = all.filter(t =>
          (t.templateName && t.templateName.toLowerCase().includes(kw)) ||
          (t.templateCode && t.templateCode.toLowerCase().includes(kw))
        );
      }
      // Client-side isActive filter.
      if (searchForm.value.isActive !== '') {
        const want = searchForm.value.isActive === 'true';
        all = all.filter(t => t.isActive === want);
      }
      pagination.value.total = all.length;
      const start = (pagination.value.page - 1) * pagination.value.size;
      tableData.value = all.slice(start, start + pagination.value.size);
    } else if (response.success === false) {
      notify.error(response.message || '加载图表模板失败');
    }
  } catch (error) {
    // Apr 18 2026 bug #55: axios interceptor 已吐精确错误, 这里 fallback toast
    // 会覆盖真实 message (Rule 7 "吞 message")。
    console.error('加载图表模板失败:', error);
  } finally {
    loading.value = false;
  }
}

// ============ 搜索操作 ============
function handleSearch() {
  pagination.value.page = 1;
  loadData();
}

function handleReset() {
  searchForm.value = { keyword: '', type: '', category: '', isActive: '' };
  handleSearch();
}

function handlePageChange(page: number) {
  pagination.value.page = page;
  loadData();
}

// ============ 新增/编辑 ============
function handleAdd() {
  dialogTitle.value = '新建图表模板';
  editForm.value = {
    templateName: '',
    templateCode: '',
    chartType: 'LINE',
    category: '',
    description: '',
    chartOptions: getDefaultConfig('LINE'),
    isActive: true
  };
  dialogVisible.value = true;
}

function handleEdit(row: ChartTemplate) {
  dialogTitle.value = '编辑图表模板';
  editForm.value = { ...row };
  dialogVisible.value = true;
}

async function handleSubmit() {
  if (!formRef.value) return;

  try {
    await formRef.value.validate();
  } catch {
    return;
  }

  dialogLoading.value = true;
  try {
    let response;
    if (editForm.value.id) {
      response = await updateChartTemplate(editForm.value.id, editForm.value);
    } else {
      response = await createChartTemplate(editForm.value);
    }

    if (response.success) {
      notify.success(editForm.value.id ? '更新成功' : '创建成功');
      dialogVisible.value = false;
      loadData();
    } else {
      notify.error(response.message || '保存失败');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast for ApiError.
    console.error('保存失败:', error);
  } finally {
    dialogLoading.value = false;
  }
}

// ============ 删除 ============
async function handleDelete(row: ChartTemplate) {
  try {
    await confirmBox(
      `确定要删除图表模板 "${row.templateName}" 吗？删除后无法恢复。`,
      '确认删除',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      }
    );

    const response = await deleteChartTemplate(row.id);
    if (response.success) {
      notify.success('删除成功');
      loadData();
    } else {
      notify.error(response.message || '删除失败');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast for ApiError.
    if (error !== 'cancel') console.error('删除失败:', error);
  }
}

// ============ 预览 ============
// Issue #336 fix: BE has no /preview endpoint. Display the saved chartOptions
// + dataMapping JSON inline. Real-data preview is a separate feature ticket.
function handlePreview(row: ChartTemplate) {
  previewLoading.value = false;
  previewVisible.value = true;
  previewData.value = {
    templateCode: row.templateCode,
    templateName: row.templateName,
    chartType: row.chartType,
    chartOptions: row.chartOptions ? safeParseJson(row.chartOptions) : null,
    dataMapping: row.dataMapping ? safeParseJson(row.dataMapping) : null,
    layoutConfig: row.layoutConfig ? safeParseJson(row.layoutConfig) : null,
  };
}

function safeParseJson(str: string): unknown {
  try { return JSON.parse(str); } catch { return str; }
}

// ============ 辅助方法 ============
function getTypeLabel(type: string) {
  const option = chartTypeOptions.find(o => o.value === type);
  return option?.label || type;
}

function getTypeTagType(type: string) {
  const map: Record<string, string> = {
    'LINE': 'primary',
    'BAR': 'success',
    'PIE': 'warning',
    'GAUGE': 'danger',
    'HEATMAP': '',
    'MAP': 'info',
    'RANKING': '',
    'KPI': 'primary',
    'COMBINED': 'info'
  };
  return map[type] || 'info';
}

function getCategoryLabel(category: string) {
  const option = categoryOptions.find(o => o.value === category);
  return option?.label || category;
}

function formatDate(dateStr?: string) {
  if (!dateStr) return '-';
  return new Date(dateStr).toLocaleString('zh-CN');
}

function getDefaultConfig(type: string): string {
  const configs: Record<string, object> = {
    LINE: {
      xAxis: { type: 'category' },
      yAxis: { type: 'value' },
      series: [{ type: 'line', smooth: true }]
    },
    BAR: {
      xAxis: { type: 'category' },
      yAxis: { type: 'value' },
      series: [{ type: 'bar' }]
    },
    PIE: {
      series: [{ type: 'pie', radius: '50%' }]
    },
    GAUGE: {
      series: [{ type: 'gauge', min: 0, max: 100 }]
    },
    KPI: {
      title: '',
      value: 0,
      unit: '',
      trend: 'up'
    }
  };
  return JSON.stringify(configs[type] || {}, null, 2);
}

function handleTypeChange(type: string) {
  if (!editForm.value.id) {
    editForm.value.chartOptions = getDefaultConfig(type);
  }
}

function goBack() {
  router.push('/system/smartbi-config');
}
</script>

<template>
  <div class="page-container">
    <!-- 面包屑导航 -->
    <div class="page-breadcrumb">
      <CompatButton icon="i-lucide-arrow-left" link @click="goBack">返回配置中心</CompatButton>
      <CompatDivider direction="vertical" />
      <span class="breadcrumb-current">图表模板配置</span>
    </div>

    <!-- 搜索栏 -->
    <UCard class="search-card">
      <CompatForm :model="searchForm" inline>
        <CompatFormItem label="关键词">
          <CompatInput
            v-model="searchForm.keyword"
            placeholder="名称/代码"
            clearable
            style="width: 180px"
            @keyup.enter="handleSearch"
          />
        </CompatFormItem>
        <CompatFormItem label="图表类型">
          <CompatSelect v-model="searchForm.type" placeholder="全部类型" clearable style="width: 130px">
            <CompatOption
              v-for="option in chartTypeOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="分类">
          <CompatSelect v-model="searchForm.category" placeholder="全部分类" clearable style="width: 130px">
            <CompatOption
              v-for="option in categoryOptions"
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
          <span>图表模板列表</span>
          <CompatButton type="primary" icon="i-lucide-plus" @click="handleAdd">
            新建模板
          </CompatButton>
        </div>
      </template>

      <CompatTable :data="tableData" :loading="loading" empty-text="暂无数据" stripe border>
        <CompatTableColumn prop="templateCode" label="模板代码" width="180">
          <template #default="{ row }">
            <code class="template-code">{{ row.templateCode }}</code>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="templateName" label="模板名称" min-width="160" show-overflow-tooltip />
        <CompatTableColumn prop="chartType" label="图表类型" width="110" align="center">
          <template #default="{ row }">
            <CompatTag :type="getTypeTagType(row.chartType)" size="small">
              {{ getTypeLabel(row.chartType) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="category" label="分类" width="110" align="center">
          <template #default="{ row }">
            <CompatTag type="info" size="small">
              {{ getCategoryLabel(row.category) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="factoryId" label="工厂" width="120">
          <template #default="{ row }">
            {{ row.factoryId || '全局' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="description" label="描述" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.description || '-' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="isActive" label="状态" width="80" align="center">
          <template #default="{ row }">
            <CompatTag :type="row.isActive ? 'success' : 'info'" size="small">
              {{ row.isActive ? '启用' : '禁用' }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="updatedAt" label="更新时间" width="170">
          <template #default="{ row }">
            {{ formatDate(row.updatedAt) }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="200" fixed="right" align="center">
          <template #default="{ row }">
            <CompatButton type="primary" link icon="i-lucide-eye" @click="handlePreview(row)">
              预览
            </CompatButton>
            <CompatButton type="primary" link icon="i-lucide-pencil" @click="handleEdit(row)">
              编辑
            </CompatButton>
            <CompatButton type="danger" link icon="i-lucide-trash-2" @click="handleDelete(row)">
              删除
            </CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <CompatPagination
        v-if="pagination.total > 0"
        v-model:current-page="pagination.page"
        :page-size="pagination.size"
        :total="pagination.total"
        layout="total, prev, pager, next"
        @current-change="handlePageChange"
        class="pagination"
      />

      <div v-if="tableData.length === 0 && !loading" class="empty-state">
        <CompatEmpty description="暂无图表模板">
          <CompatButton type="primary" @click="handleAdd">创建模板</CompatButton>
        </CompatEmpty>
      </div>
    </UCard>

    <!-- 编辑对话框 -->
    <CompatDialog
      v-model="dialogVisible"
      :title="dialogTitle"
      width="700px"
      destroy-on-close
    >
      <CompatForm
        ref="formRef"
        :model="editForm"
        :rules="formRules"
        label-width="100px"
        style="padding-right: 20px"
      >
        <CompatRow :gutter="20">
          <CompatCol :span="12">
            <CompatFormItem label="模板名称" prop="templateName">
              <CompatInput v-model="editForm.templateName" placeholder="请输入模板名称" maxlength="50" show-word-limit />
            </CompatFormItem>
          </CompatCol>
          <CompatCol :span="12">
            <CompatFormItem label="模板代码" prop="templateCode">
              <CompatInput
                v-model="editForm.templateCode"
                placeholder="如: SALES_TREND_LINE"
                :disabled="!!editForm.id"
                maxlength="50"
              />
            </CompatFormItem>
          </CompatCol>
        </CompatRow>
        <CompatRow :gutter="20">
          <CompatCol :span="12">
            <CompatFormItem label="图表类型" prop="chartType">
              <CompatSelect
                v-model="editForm.chartType"
                placeholder="请选择图表类型"
                style="width: 100%"
                @change="handleTypeChange"
              >
                <CompatOption
                  v-for="option in chartTypeOptions"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </CompatSelect>
            </CompatFormItem>
          </CompatCol>
          <CompatCol :span="12">
            <CompatFormItem label="分类" prop="category">
              <CompatSelect v-model="editForm.category" placeholder="请选择分类" style="width: 100%">
                <CompatOption
                  v-for="option in categoryOptions"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </CompatSelect>
            </CompatFormItem>
          </CompatCol>
        </CompatRow>
        <CompatFormItem label="工厂ID">
          <CompatInput
            v-model="editForm.factoryId"
            placeholder="留空 = 全局模板; 或填工厂代码 (如 F001)"
            clearable
            maxlength="32"
          />
          <div class="form-tip">全局模板对所有工厂可见; 工厂级模板覆盖同名全局模板</div>
        </CompatFormItem>
        <CompatFormItem label="图表配置">
          <CompatInput
            v-model="editForm.chartOptions"
            type="textarea"
            :rows="8"
            placeholder="JSON 格式的 ECharts 配置"
            class="config-textarea"
          />
          <div class="form-tip">请输入有效的 JSON 格式配置，将作为 ECharts option 使用</div>
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput
            v-model="editForm.description"
            type="textarea"
            :rows="2"
            placeholder="模板用途说明"
            maxlength="200"
            show-word-limit
          />
        </CompatFormItem>
        <CompatFormItem label="状态">
          <CompatSwitch v-model="editForm.isActive" active-text="启用" inactive-text="禁用" />
        </CompatFormItem>
      </CompatForm>

      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="dialogLoading" @click="handleSubmit">
          确定
        </CompatButton>
      </template>
    </CompatDialog>

    <!-- 预览对话框 -->
    <CompatDialog
      v-model="previewVisible"
      title="图表预览"
      width="min(800px, 92vw)"
      destroy-on-close
    >
      <div class="preview-container">
        <CompatSkeleton v-if="previewLoading" :rows="6" animated />
        <div v-else-if="previewData" class="preview-content">
          <CompatAlert type="info" :closable="false">
            预览功能需要后端返回实际数据和图表配置，当前显示配置信息。
          </CompatAlert>
          <pre class="preview-json">{{ JSON.stringify(previewData, null, 2) }}</pre>
        </div>
        <CompatEmpty v-else description="无法获取预览数据" />
      </div>
    </CompatDialog>
  </div>
</template>

<style lang="scss" scoped>
.page-container {
  padding: 20px;
}

.page-breadcrumb {
  display: flex;
  align-items: center;
  margin-bottom: 16px;
  padding: 8px 0;

  .breadcrumb-current {
    font-size: 14px;
    color: var(--text-color-primary);
    font-weight: 500;
  }
}

.search-card {
  margin-bottom: 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.template-code {
  background-color: #f5f5f5;
  padding: 2px 6px;
  border-radius: 4px;
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: 12px;
}

.pagination {
  margin-top: 20px;
  justify-content: flex-end;
}

.empty-state {
  padding: 40px 0;
}

.form-tip {
  font-size: 12px;
  color: var(--text-color-secondary);
  margin-top: 4px;
}

.config-textarea {
  :deep(textarea) {
    font-family: 'Consolas', 'Monaco', monospace;
    font-size: 13px;
    line-height: 1.5;
  }
}

.preview-container {
  min-height: 300px;

  .preview-content {
    .preview-json {
      margin-top: 16px;
      padding: 16px;
      background-color: #f5f5f5;
      border-radius: 4px;
      font-family: 'Consolas', 'Monaco', monospace;
      font-size: 12px;
      overflow: auto;
      max-height: 400px;
    }
  }
}
</style>
