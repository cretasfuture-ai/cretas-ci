<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import {
  CompatButton,
  CompatDialog,
  CompatDivider,
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatPagination,
  CompatSelect,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useFinanceFeedback } from '@/views/finance/financeFeedback';
import {
  getDataSources,
  createDataSource,
  updateDataSource,
  deleteDataSource,
  testDataSourceConnection,
  type DataSource
} from '@/api/smartbi-config';

const router = useRouter();
const authStore = useAuthStore();
const { notify, confirmBox } = useFinanceFeedback();
const factoryId = computed(() => authStore.factoryId);

// 数据状态
const loading = ref(false);
const tableData = ref<DataSource[]>([]);
const pagination = ref({ page: 1, size: 10, total: 0 });

// 搜索表单
const searchForm = ref({
  keyword: '',
  type: '',
  isActive: '' as '' | 'true' | 'false'
});

// 编辑对话框
const dialogVisible = ref(false);
const dialogTitle = ref('');
const dialogLoading = ref(false);
const formRef = ref();
const editForm = ref<Partial<DataSource>>({
  name: '',
  code: '',
  type: 'DATABASE',
  description: '',
  connectionConfig: '',
  refreshInterval: 60,
  isActive: true
});

// 数据源类型选项
const typeOptions = [
  { value: 'DATABASE', label: '数据库', icon: 'Coin' },
  { value: 'API', label: 'API接口', icon: 'Link' },
  { value: 'EXCEL', label: 'Excel文件', icon: 'Document' },
  { value: 'CUSTOM', label: '自定义', icon: 'Setting' }
];

// 表单验证规则
const formRules = {
  name: [
    { required: true, message: '请输入数据源名称', trigger: 'blur' },
    { max: 50, message: '名称不能超过50个字符', trigger: 'blur' }
  ],
  code: [
    { required: true, message: '请输入数据源代码', trigger: 'blur' },
    { pattern: /^[A-Z][A-Z0-9_]*$/, message: '代码必须以大写字母开头，只能包含大写字母、数字和下划线', trigger: 'blur' }
  ],
  type: [
    { required: true, message: '请选择数据源类型', trigger: 'change' }
  ]
};

// ============ 初始化 ============
onMounted(() => {
  loadData();
});

// ============ 数据加载 ============
async function loadData() {
  loading.value = true;
  try {
    const params: Record<string, unknown> = {
      page: pagination.value.page - 1,
      size: pagination.value.size
    };
    if (searchForm.value.keyword) params.keyword = searchForm.value.keyword;
    if (searchForm.value.type) params.type = searchForm.value.type;
    if (searchForm.value.isActive !== '') params.isActive = searchForm.value.isActive === 'true';

    if (!factoryId.value) {
      notify.warning('未登录或缺少工厂上下文，请重新登录');
      return;
    }
    const response = await getDataSources(factoryId.value, params);
    if (response.success && response.data) {
      tableData.value = response.data.content || [];
      pagination.value.total = response.data.totalElements || 0;
    } else if (response.success === false) {
      notify.error(response.message || '加载数据源失败');
    }
  } catch (error) {
    // Apr 18 2026 bug #55: 去掉 catch 里的 fallback toast — axios interceptor
    // 已经显示后端精确 message (含 status + url), 这里再 toast 泛泛"加载数据失败"
    // 覆盖了真实原因。Rule 7 "前端吞 message" 违规。
    console.error('加载数据源失败:', error);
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
  searchForm.value = { keyword: '', type: '', isActive: '' };
  handleSearch();
}

function handlePageChange(page: number) {
  pagination.value.page = page;
  loadData();
}

// ============ 新增/编辑 ============
function resetEditForm() {
  editForm.value = { name: '', code: '', type: 'DATABASE', description: '', connectionConfig: '', refreshInterval: 60, isActive: true };
}

function handleAdd() {
  dialogTitle.value = '新建数据源';
  resetEditForm();
  dialogVisible.value = true;
}

function handleEdit(row: DataSource) {
  dialogTitle.value = '编辑数据源';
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

  if (!factoryId.value) {
    notify.warning('未登录或缺少工厂上下文，请重新登录');
    return;
  }

  dialogLoading.value = true;
  try {
    let response;
    if (editForm.value.id) {
      response = await updateDataSource(factoryId.value, editForm.value.id, editForm.value);
    } else {
      response = await createDataSource(factoryId.value, editForm.value);
    }

    if (response.success) {
      notify.success(editForm.value.id ? '更新成功' : '创建成功');
      dialogVisible.value = false;
      resetEditForm();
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
async function handleDelete(row: DataSource) {
  try {
    await confirmBox(
      `确定要删除数据源 "${row.name}" 吗？删除后无法恢复。`,
      '确认删除',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      }
    );

    if (!factoryId.value) {
      notify.warning('未登录或缺少工厂上下文，请重新登录');
      return;
    }
    const response = await deleteDataSource(factoryId.value, row.id);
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

// ============ 测试连接 ============
async function handleTestConnection(row: DataSource) {
  try {
    if (!factoryId.value) {
      notify.warning('未登录或缺少工厂上下文，请重新登录');
      return;
    }
    notify.info('正在测试连接...');
    const response = await testDataSourceConnection(factoryId.value, row.id);
    if (response.success && response.data?.success) {
      notify.success('连接测试成功');
    } else {
      notify.warning(response.data?.message || '连接测试失败');
    }
  } catch (error) {
    console.error('测试连接失败:', error);
    notify.error('测试连接失败');
  }
}

// ============ 辅助方法 ============
function getTypeLabel(type: string) {
  const option = typeOptions.find(o => o.value === type);
  return option?.label || type;
}

function getTypeTagType(type: string) {
  const map: Record<string, string> = {
    'DATABASE': 'primary',
    'API': 'success',
    'EXCEL': 'warning',
    'CUSTOM': 'info'
  };
  return map[type] || 'info';
}

function formatDate(dateStr?: string) {
  if (!dateStr) return '-';
  return new Date(dateStr).toLocaleString('zh-CN');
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
      <span class="breadcrumb-current">数据源配置</span>
    </div>

    <!-- 搜索栏 -->
    <UCard class="search-card">
      <CompatForm :model="searchForm" inline>
        <CompatFormItem label="关键词">
          <CompatInput
            v-model="searchForm.keyword"
            placeholder="名称/代码"
            clearable
            style="width: 200px"
            @keyup.enter="handleSearch"
          />
        </CompatFormItem>
        <CompatFormItem label="类型">
          <CompatSelect v-model="searchForm.type" placeholder="全部类型" clearable style="width: 140px">
            <CompatOption
              v-for="option in typeOptions"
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
          <span>数据源列表</span>
          <CompatButton type="primary" icon="i-lucide-plus" @click="handleAdd">
            新建数据源
          </CompatButton>
        </div>
      </template>

      <CompatTable :data="tableData" :loading="loading" empty-text="暂无数据" stripe border>
        <CompatTableColumn prop="code" label="代码" width="150">
          <template #default="{ row }">
            <code class="source-code">{{ row.code }}</code>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="name" label="名称" min-width="180" show-overflow-tooltip />
        <CompatTableColumn prop="type" label="类型" width="120" align="center">
          <template #default="{ row }">
            <CompatTag :type="getTypeTagType(row.type)" size="small">
              {{ getTypeLabel(row.type) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="refreshInterval" label="刷新间隔" width="120" align="center">
          <template #default="{ row }">
            {{ row.refreshInterval ? `${row.refreshInterval}秒` : '-' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="description" label="描述" min-width="200" show-overflow-tooltip>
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
            <CompatButton type="primary" link icon="i-lucide-plug" @click="handleTestConnection(row)">
              测试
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
        <CompatEmpty description="暂无数据源配置">
          <CompatButton type="primary" @click="handleAdd">创建数据源</CompatButton>
        </CompatEmpty>
      </div>
    </UCard>

    <!-- 编辑对话框 -->
    <CompatDialog
      v-model="dialogVisible"
      :title="dialogTitle"
      width="600px"
      destroy-on-close
    >
      <CompatForm
        ref="formRef"
        :model="editForm"
        :rules="formRules"
        label-width="100px"
        style="padding-right: 20px"
      >
        <CompatFormItem label="数据源名称" prop="name">
          <CompatInput v-model="editForm.name" placeholder="请输入数据源名称" maxlength="50" show-word-limit />
        </CompatFormItem>
        <CompatFormItem label="数据源代码" prop="code">
          <CompatInput
            v-model="editForm.code"
            placeholder="如: SALES_DB, API_INVENTORY"
            :disabled="!!editForm.id"
            maxlength="50"
          />
          <div class="form-tip">代码创建后不可修改，用于系统内部引用</div>
        </CompatFormItem>
        <CompatFormItem label="类型" prop="type">
          <CompatSelect v-model="editForm.type" placeholder="请选择类型" style="width: 100%">
            <CompatOption
              v-for="option in typeOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="刷新间隔">
          <CompatInputNumber
            v-model="editForm.refreshInterval"
            :min="0"
            :max="86400"
            placeholder="秒"
            style="width: 200px"
          />
          <span class="form-suffix">秒 (0 表示不自动刷新)</span>
        </CompatFormItem>
        <CompatFormItem label="连接配置">
          <CompatInput
            v-model="editForm.connectionConfig"
            type="textarea"
            :rows="4"
            placeholder="JSON 格式的连接配置，如数据库连接字符串、API 密钥等"
          />
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput
            v-model="editForm.description"
            type="textarea"
            :rows="2"
            placeholder="数据源用途说明"
            maxlength="200"
            show-word-limit
          />
        </CompatFormItem>
        <CompatFormItem label="状态">
          <CompatSwitch v-model="editForm.isActive" active-text="启用" inactive-text="禁用" />
        </CompatFormItem>
      </CompatForm>

      <template #footer>
        <CompatButton @click="dialogVisible = false; resetEditForm()">取消</CompatButton>
        <CompatButton type="primary" :loading="dialogLoading" @click="handleSubmit">
          确定
        </CompatButton>
      </template>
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

.source-code {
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

.form-suffix {
  margin-left: 8px;
  font-size: 13px;
  color: var(--text-color-secondary);
}
</style>
