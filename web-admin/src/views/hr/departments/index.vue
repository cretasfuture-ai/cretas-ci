<script setup lang="ts">
import {
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatPagination,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
} from '@/components/compat';
import { useHrFeedback } from '../hrFeedback';
import ClayIllustration from '@/components/common/ClayIllustration.vue';
import { useT } from '@/i18n-pilot/useT';

const { t } = useT();
const { notify, confirmBox } = useHrFeedback();
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get, post, put, del } from '@/api/request';
import type { TableRow } from '@/types/api';

const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('hr'));

const loading = ref(false);
const tableData = ref<TableRow[]>([]);
const pagination = ref({ page: 1, size: 10, total: 0 });
const searchKeyword = ref('');

// 对话框
const dialogVisible = ref(false);
const dialogLoading = ref(false);
const isEdit = ref(false);
const departmentForm = ref({
  id: '',
  name: '',
  code: '',
  parentId: '',
  managerId: '',
  description: ''
});
const users = ref<TableRow[]>([]);
const parentDepartments = ref<TableRow[]>([]);

onMounted(() => {
  loadData();
  loadUsers();
});

async function loadData() {
  if (!factoryId.value) return;

  loading.value = true;
  try {
    const response = await get(`/${factoryId.value}/departments`, {
      params: {
        page: pagination.value.page,
        size: pagination.value.size,
        keyword: searchKeyword.value || undefined
      }
    });
    if (response.success && response.data) {
      tableData.value = response.data.content || [];
      pagination.value.total = response.data.totalElements || 0;
      // 用于父部门选择
      parentDepartments.value = response.data.content || [];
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

async function loadUsers() {
  if (!factoryId.value) return;
  try {
    const response = await get(`/${factoryId.value}/users`, {
      params: { size: 100 }
    });
    if (response.success && response.data) {
      users.value = response.data.content || response.data || [];
    }
  } catch (error) {
    console.error('加载用户列表失败:', error);
    notify.error('加载用户列表失败');
  }
}

function handleSearch() {
  pagination.value.page = 1;
  loadData();
}

function handleRefresh() {
  searchKeyword.value = '';
  pagination.value.page = 1;
  loadData();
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
  isEdit.value = false;
  departmentForm.value = {
    id: '',
    name: '',
    code: '',
    parentId: '',
    managerId: '',
    description: ''
  };
  dialogVisible.value = true;
}

function handleEdit(row: TableRow) {
  isEdit.value = true;
  departmentForm.value = {
    id: row.id,
    name: row.name,
    code: row.code || '',
    parentId: row.parentId || '',
    managerId: row.managerId || '',
    description: row.description || ''
  };
  dialogVisible.value = true;
}

async function submitForm() {
  if (!departmentForm.value.name) {
    notify.warning('请填写部门名称');
    return;
  }

  dialogLoading.value = true;
  try {
    let response;
    if (isEdit.value) {
      response = await put(`/${factoryId.value}/departments/${departmentForm.value.id}`, departmentForm.value);
    } else {
      response = await post(`/${factoryId.value}/departments`, departmentForm.value);
    }
    if (response.success) {
      notify.success(isEdit.value ? '更新成功' : '创建成功');
      dialogVisible.value = false;
      loadData();
    } else {
      notify.error(response.message || '操作失败');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast; debug-only log.
    console.error('[提交失败]', error);
  } finally {
    dialogLoading.value = false;
  }
}

async function handleDelete(row: TableRow) {
  try {
    await confirmBox('确定删除此部门? 请确保部门下没有员工。', '提示', { type: 'warning' });
    const response = await del(`/${factoryId.value}/departments/${row.id}`);
    if (response.success) {
      notify.success('删除成功');
      loadData();
    } else {
      notify.error(response.message || '删除失败');
    }
  } catch (error) {
    // Interceptor shows specific toast; dedupe fallback
    if (error !== 'cancel') console.error('[失败]', error);
  }
}
</script>

<template>
  <div class="page-wrapper">
    <UCard class="page-card">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">部门管理</span>
            <span class="data-count">共 {{ pagination.total }} 个部门</span>
          </div>
          <div class="header-right">
            <CompatButton v-if="canWrite" type="primary" icon="i-lucide-plus" @click="handleCreate">
              新建部门
            </CompatButton>
          </div>
        </div>
      </template>

      <div class="search-bar">
        <CompatInput
          v-model="searchKeyword"
          placeholder="搜索部门名称/编码"
          prefix-icon="i-lucide-search"
          clearable
          style="width: 280px"
          @keyup.enter="handleSearch"
        />
        <CompatButton type="primary" icon="i-lucide-search" @click="handleSearch">搜索</CompatButton>
        <CompatButton icon="i-lucide-refresh-cw" @click="handleRefresh">重置</CompatButton>
      </div>

      <CompatTable :data="tableData" :loading="loading" :empty-text="t('common.emptyTable')" stripe border style="width: 100%">
        <template #empty>
          <ClayIllustration class="mx-auto" name="empty-people" :width="96" :height="96" />
          <div>{{ t('common.emptyTable') }}</div>
        </template>
        <CompatTableColumn prop="name" label="部门名称" min-width="150" />
        <CompatTableColumn prop="code" label="部门编码" width="120" />
        <CompatTableColumn prop="parentName" label="上级部门" width="150">
          <template #default="{ row }">
            {{ row.parentName || '-' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="managerName" label="负责人" width="120">
          <template #default="{ row }">
            {{ row.managerName || '-' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="memberCount" label="成员数" width="100" align="center" />
        <CompatTableColumn prop="description" label="描述" min-width="200" show-overflow-tooltip />
        <CompatTableColumn prop="createdAt" label="创建时间" width="180" />
        <CompatTableColumn label="操作" width="150" fixed="right" align="center">
          <template #default="{ row }">
            <CompatButton
              v-if="canWrite"
              type="primary"
              link
              size="small"
              icon="i-lucide-pencil"
              @click="handleEdit(row)"
            >编辑</CompatButton>
            <CompatButton
              v-if="canWrite"
              type="danger"
              link
              size="small"
              icon="i-lucide-trash-2"
              @click="handleDelete(row)"
            >删除</CompatButton>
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

    <!-- 编辑对话框 -->
    <CompatDialog v-model="dialogVisible" :title="isEdit ? '编辑部门' : '新建部门'" width="500px">
      <CompatForm :model="departmentForm" label-width="100px">
        <CompatFormItem label="部门名称" required>
          <CompatInput v-model="departmentForm.name" placeholder="请输入部门名称" />
        </CompatFormItem>
        <CompatFormItem label="部门编码">
          <CompatInput v-model="departmentForm.code" placeholder="请输入部门编码" />
        </CompatFormItem>
        <CompatFormItem label="上级部门">
          <CompatSelect v-model="departmentForm.parentId" placeholder="选择上级部门" clearable style="width: 100%">
            <CompatOption
              v-for="item in parentDepartments.filter(d => d.id !== departmentForm.id)"
              :key="item.id"
              :label="item.name"
              :value="item.id"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="负责人">
          <CompatSelect v-model="departmentForm.managerId" placeholder="选择负责人" clearable filterable style="width: 100%">
            <CompatOption
              v-for="item in users"
              :key="item.id"
              :label="`${item.realName || item.username} (${item.phoneNumber})`"
              :value="item.id"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="departmentForm.description" type="textarea" :rows="3" placeholder="请输入部门描述" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="dialogLoading" @click="submitForm">确定</CompatButton>
      </template>
    </CompatDialog>
  </div>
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
