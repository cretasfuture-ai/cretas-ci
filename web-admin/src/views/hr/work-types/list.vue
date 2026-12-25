<script setup lang="ts">
/**
 * 工种字典管理 (work_types)
 *
 * 张权 Apr 29 2026 audit P0 fix: 后端 /work-types 全 CRUD 齐全, 前端零页面.
 * 13 个后端实体引用 work_type_id (TimeClockRecord/WorkSession/PieceRateRule/
 * EmployeeProcessSegment), 没工种数据 → 计件工资/打卡分类/工时统计全断.
 */
import {
  CompatButton,
  CompatDialog,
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
import { useHrFeedback } from '../hrFeedback';
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get, post, put, del } from '@/api/request';
import type { TableRow } from '@/types/api';

const { notify, confirmBox } = useHrFeedback();

const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('hr'));

const loading = ref(false);
const tableData = ref<TableRow[]>([]);
const pagination = ref({ page: 1, size: 20, total: 0 });
const searchKeyword = ref('');

onMounted(loadData);

async function loadData() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await get(`/${factoryId.value}/work-types`, {
      params: {
        page: pagination.value.page,
        size: pagination.value.size,
        keyword: searchKeyword.value || undefined,
      },
    });
    if (res.success && res.data) {
      tableData.value = res.data.content || res.data || [];
      pagination.value.total = res.data.totalElements ?? tableData.value.length;
    }
  } catch (e) { console.error(e); }
  finally { loading.value = false; }
}

const dialogVisible = ref(false);
const editingId = ref<string | null>(null);
const form = ref({
  code: '',
  name: '',
  category: '',
  department: '',
  description: '',
  hourlyRate: 0,
  billingType: 'HOURLY',
  hazardLevel: 1,
  certificationRequired: false,
  isActive: true,
});
const dialogTitle = computed(() => (editingId.value ? '编辑工种' : '新建工种'));

function openCreate() {
  editingId.value = null;
  form.value = {
    code: '',
    name: '',
    category: '',
    department: '',
    description: '',
    hourlyRate: 0,
    billingType: 'HOURLY',
    hazardLevel: 1,
    certificationRequired: false,
    isActive: true,
  };
  dialogVisible.value = true;
}

function openEdit(row: TableRow) {
  editingId.value = String(row.id || '');
  form.value = {
    code: String(row.code || ''),
    name: String(row.name || ''),
    category: String(row.category || ''),
    department: String(row.department || ''),
    description: String(row.description || ''),
    hourlyRate: Number(row.hourlyRate || 0),
    billingType: String(row.billingType || 'HOURLY'),
    hazardLevel: Number(row.hazardLevel || 1),
    certificationRequired: !!row.certificationRequired,
    isActive: row.isActive !== false,
  };
  dialogVisible.value = true;
}

const submitting = ref(false);
async function handleSave() {
  if (!form.value.name) return notify.warning('请填写工种名称');
  if (!form.value.code) return notify.warning('请填写工种编码');
  submitting.value = true;
  try {
    if (editingId.value) {
      const res = await put(`/${factoryId.value}/work-types/${editingId.value}`, form.value);
      if (res.success) notify.success('更新成功');
    } else {
      const res = await post(`/${factoryId.value}/work-types`, form.value);
      if (res.success) notify.success('创建成功');
    }
    dialogVisible.value = false;
    loadData();
  } catch (e) { console.error(e); }
  finally { submitting.value = false; }
}

async function handleDelete(row: TableRow) {
  try {
    await confirmBox(
      `确定删除工种「${row.name}」? 已分配此工种的员工的历史记录仍保留, 但无法新分配.`,
      '删除确认',
      { type: 'warning' },
    );
    const res = await del(`/${factoryId.value}/work-types/${row.id}`);
    if (res.success) {
      notify.success('删除成功');
      loadData();
    }
  } catch { /* user cancelled */ }
}

async function handleToggleStatus(row: TableRow) {
  try {
    const res = await put(`/${factoryId.value}/work-types/${row.id}/toggle-status`, {});
    if (res.success) {
      notify.success('状态已更新');
      loadData();
    }
  } catch (e) { console.error(e); }
}

function handleSearch() { pagination.value.page = 1; loadData(); }
function handleRefresh() { searchKeyword.value = ''; pagination.value.page = 1; loadData(); }
function handlePageChange(p: number) { pagination.value.page = p; loadData(); }
function handleSizeChange(s: number) { pagination.value.size = s; pagination.value.page = 1; loadData(); }

const billingTypeMap: Record<string, string> = {
  HOURLY: '小时工',
  PIECE: '计件',
  DAILY: '日薪',
  MONTHLY: '月薪',
};
</script>

<template>
  <div class="page-wrapper">
    <UCard class="page-card">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">工种字典</span>
            <span class="data-count">共 {{ pagination.total }} 条记录</span>
          </div>
          <div class="header-right">
            <CompatButton v-if="canWrite" type="primary" icon="i-lucide-plus" @click="openCreate">
              新建工种
            </CompatButton>
          </div>
        </div>
      </template>

      <div class="search-bar">
        <CompatInput
          v-model="searchKeyword"
          placeholder="搜索工种名称 / 编码"
          clearable
          style="width: 280px"
          @keyup.enter="handleSearch"
        />
        <CompatButton icon="i-lucide-search" @click="handleSearch">搜索</CompatButton>
        <CompatButton icon="i-lucide-refresh-cw" @click="handleRefresh">重置</CompatButton>
      </div>

      <CompatTable :loading="loading" :data="tableData" stripe>
        <CompatTableColumn prop="code" label="工种编码" width="140" />
        <CompatTableColumn prop="name" label="工种名称" min-width="160" />
        <CompatTableColumn prop="department" label="所属部门" width="120" />
        <CompatTableColumn label="计费方式" width="100">
          <template #default="{ row }">{{ billingTypeMap[row.billingType] || row.billingType || '-' }}</template>
        </CompatTableColumn>
        <CompatTableColumn prop="hourlyRate" label="时薪 (元)" width="120">
          <template #default="{ row }">
            {{ row.hourlyRate != null ? `¥${Number(row.hourlyRate).toFixed(2)}` : '-' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="证书要求" width="100">
          <template #default="{ row }">
            <CompatTag v-if="row.certificationRequired" type="warning" size="small">需证书</CompatTag>
            <span v-else>—</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="状态" width="80">
          <template #default="{ row }">
            <CompatTag v-if="row.isActive" type="success" size="small">启用</CompatTag>
            <CompatTag v-else type="info" size="small">停用</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <CompatButton v-if="canWrite" link type="primary" icon="i-lucide-pencil" @click="openEdit(row)">编辑</CompatButton>
            <CompatButton v-if="canWrite" link type="warning" @click="handleToggleStatus(row)">
              {{ row.isActive ? '停用' : '启用' }}
            </CompatButton>
            <CompatButton v-if="canWrite" link type="danger" icon="i-lucide-trash-2" @click="handleDelete(row)">删除</CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <CompatPagination
        v-model:current-page="pagination.page"
        v-model:page-size="pagination.size"
        :total="pagination.total"
        :page-sizes="[10, 20, 50, 100]"
        layout="total, sizes, prev, pager, next, jumper"
        style="margin-top: 16px; justify-content: flex-end"
        @current-change="handlePageChange"
        @size-change="handleSizeChange"
      />
    </UCard>

    <CompatDialog v-model="dialogVisible" :title="dialogTitle" width="600px" destroy-on-close>
      <CompatForm :model="form" label-width="100px">
        <CompatFormItem label="工种编码" required>
          <CompatInput v-model="form.code" placeholder="如 WT001" :disabled="!!editingId" />
        </CompatFormItem>
        <CompatFormItem label="工种名称" required>
          <CompatInput v-model="form.name" placeholder="如 卤煮工 / 包装工 / 质检员" />
        </CompatFormItem>
        <CompatFormItem label="所属部门">
          <CompatInput v-model="form.department" placeholder="如 生产车间 / 包装车间" />
        </CompatFormItem>
        <CompatFormItem label="计费方式">
          <CompatSelect v-model="form.billingType" style="width: 100%">
            <CompatOption label="小时工 (HOURLY)" value="HOURLY" />
            <CompatOption label="计件 (PIECE)" value="PIECE" />
            <CompatOption label="日薪 (DAILY)" value="DAILY" />
            <CompatOption label="月薪 (MONTHLY)" value="MONTHLY" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="时薪 (元)">
          <CompatInputNumber v-model="form.hourlyRate" :min="0" :precision="2" style="width: 100%" />
        </CompatFormItem>
        <CompatFormItem label="风险等级">
          <CompatSelect v-model="form.hazardLevel" style="width: 100%">
            <CompatOption label="1 - 普通" :value="1" />
            <CompatOption label="2 - 较低" :value="2" />
            <CompatOption label="3 - 中等" :value="3" />
            <CompatOption label="4 - 较高" :value="4" />
            <CompatOption label="5 - 高危" :value="5" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="证书要求">
          <CompatSwitch v-model="form.certificationRequired" />
          <span style="margin-left: 12px; color: var(--cs-muted); font-size: 13px">
            勾选后, 分配此工种时会校验员工是否有相应证书
          </span>
        </CompatFormItem>
        <CompatFormItem label="启用状态">
          <CompatSwitch v-model="form.isActive" />
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="form.description" type="textarea" :rows="2" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="submitting" @click="handleSave">保存</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<style scoped>
.page-wrapper { padding: 20px; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.header-left { display: flex; align-items: baseline; gap: 12px; }
.page-title { font-size: 18px; font-weight: 600; }
.data-count { font-size: 13px; color: var(--cs-muted); }
.search-bar { display: flex; gap: 8px; margin-bottom: 16px; }
</style>
