<script setup lang="ts">
import ClayIllustration from '@/components/common/ClayIllustration.vue';
import { equipmentStatusTagType, equipmentStatusText } from './equipmentStatus';
import { ref, computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get, post, put, del } from '@/api/request';
import {
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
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
import SopFilesDrawer from '@/components/attachment/SopFilesDrawer.vue';
import { useT } from '@/i18n-pilot/useT';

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

const { t } = useT();

const router = useRouter();

const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('equipment'));

const deviceArtByType = new Map([
  ['IOT_SCALE', 'device-scale'], ['电子台秤', 'device-scale'],
  ['FREEZER', 'device-freezer'], ['速冻库', 'device-freezer'],
  ['COLD_STORAGE', 'device-cold-room'], ['冷藏库', 'device-cold-room'],
  ['杀菌锅', 'device-steriliser'],
  ['金属检测机', 'device-metal-detector'],
]);
const deviceArt = computed(() => deviceArtByType.get(String(detailData.value.type ?? '').trim())
  ?? deviceArtByType.get(String(detailData.value.deviceCategory ?? '')));

// SOP 文件: 读 = 能看设备页的人；上传 / 删除 = 设备可写 (equipment:read_write，后端同口径)
const sopDrawerVisible = ref(false);
const sopRow = ref<TableRow | null>(null);
function openSop(row: TableRow): void {
  if (!row.id) return;
  sopRow.value = row;
  sopDrawerVisible.value = true;
}

const loading = ref(false);
const tableData = ref<TableRow[]>([]);
const pagination = ref({ page: 1, size: 10, total: 0 });
const searchKeyword = ref('');

onMounted(() => {
  loadData();
});

async function loadData() {
  if (!factoryId.value) return;

  loading.value = true;
  try {
    const response = await get(`/${factoryId.value}/equipment`, {
      params: {
        page: pagination.value.page,
        size: pagination.value.size,
        keyword: searchKeyword.value || undefined
      }
    });
    if (response.success && response.data) {
      tableData.value = response.data.content || [];
      pagination.value.total = response.data.totalElements || 0;
    } else if (response.success === false) {
      notify(response.message || '加载数据失败', 'error');
    }
  } catch (error) {
    console.error('加载失败:', error);
    notify('加载数据失败', 'error');
  } finally {
    loading.value = false;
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

// 设备状态标签见 ./equipmentStatus.ts（LSMDEMO 复测：scrapped 显示英文原文）
const getStatusType = equipmentStatusTagType;
const getStatusText = equipmentStatusText;

const detailVisible = ref(false);
const detailData = ref<TableRow>({});

async function handleView(row: TableRow) {
  if (!factoryId.value) return;
  try {
    const response = await get(`/${factoryId.value}/equipment/${row.id}`);
    if (response.success && response.data) {
      detailData.value = response.data;
      detailVisible.value = true;
    } else {
      notify(response.message || '获取设备详情失败', 'error');
    }
  } catch (error) {
    console.error('获取设备详情失败:', error);
    notify('获取设备详情失败', 'error');
  }
}

function handleMaintenance(row: TableRow) {
  router.push({ path: '/equipment/maintenance', query: { equipmentId: row.id as string } });
}

// ==================== Create / Edit Dialog ====================
// 张权 Apr 29 2026 audit P0 fix: handleAdd/handleEdit 之前是 "开发中" stub.
// 后端 /equipment 全 CRUD 齐全 (POST/PUT/DELETE/GET), 补完 dialog form.
const formDialogVisible = ref(false);
const editingId = ref<string | null>(null);
const form = ref({
  equipmentCode: '',
  name: '',
  model: '',
  location: '',
  manufacturer: '',
  status: 'IDLE',
  notes: '',
  // Bug fix (module-verify 2026-07-03): 表单之前没有维护间隔字段, UI 建的设备永远不会
  // 设置 nextMaintenanceDate, 也就永远不会出现在"待维护"列表里 (设备维护功能事实上不可达)。
  // 用户按"天"填写 (对齐 RN 移动端 maintenanceInterval 的天数惯例), 提交时换算成后端的
  // maintenanceIntervalHours (小时)。
  maintenanceIntervalDays: null as number | null,
});
const dialogTitle = computed(() => (editingId.value ? '编辑设备' : '新建设备'));
const submitting = ref(false);

function handleAdd() {
  editingId.value = null;
  form.value = {
    equipmentCode: '',
    name: '',
    model: '',
    location: '',
    manufacturer: '',
    status: 'IDLE',
    notes: '',
    maintenanceIntervalDays: null,
  };
  formDialogVisible.value = true;
}

function handleEdit(row: TableRow) {
  editingId.value = String(row.id || '');
  const hours = row.maintenanceIntervalHours;
  const hoursNum = typeof hours === 'number' ? hours : Number(hours);
  form.value = {
    equipmentCode: String(row.equipmentCode || ''),
    name: String(row.name || ''),
    model: String(row.model || ''),
    location: String(row.location || ''),
    manufacturer: String(row.manufacturer || ''),
    status: String(row.status || 'IDLE'),
    notes: String(row.notes || ''),
    maintenanceIntervalDays: Number.isFinite(hoursNum) && hoursNum > 0 ? Math.round(hoursNum / 24) : null,
  };
  formDialogVisible.value = true;
}

async function handleSave() {
  if (!form.value.name) return notify('请填写设备名称', 'warning');
  if (!form.value.equipmentCode) return notify('请填写设备编号', 'warning');
  submitting.value = true;
  try {
    const { maintenanceIntervalDays, ...rest } = form.value;
    const payload = {
      ...rest,
      maintenanceIntervalHours: maintenanceIntervalDays ? maintenanceIntervalDays * 24 : undefined,
    };
    if (editingId.value) {
      const res = await put(`/${factoryId.value}/equipment/${editingId.value}`, payload);
      if (res.success) notify('更新成功', 'success');
    } else {
      const res = await post(`/${factoryId.value}/equipment`, payload);
      if (res.success) notify('创建成功', 'success');
    }
    formDialogVisible.value = false;
    loadData();
  } catch (e) { console.error(e); }
  finally { submitting.value = false; }
}

async function handleDelete(row: TableRow) {
  try {
    await openMessageBox(
      'confirm',
      `确定删除设备「${row.name}」? 该设备的维护记录、告警历史仍保留, 但无法新分配工单.`,
      '删除确认',
      { type: 'warning' },
    );
    const res = await del(`/${factoryId.value}/equipment/${row.id}`);
    if (res.success) {
      notify('删除成功', 'success');
      loadData();
    }
  } catch { /* user cancelled */ }
}
</script>

<template>
  <div class="page-wrapper">
    <UCard class="page-card" :ui="{ header: 'px-5 py-4 border-b border-[var(--cs-border)]', body: 'flex flex-1 flex-col p-5' }">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">设备管理</span>
            <span class="data-count">共 {{ pagination.total }} 条记录</span>
          </div>
          <div class="header-right">
            <CompatButton v-if="canWrite" type="primary" icon="i-lucide-plus" @click="handleAdd">添加设备</CompatButton>
          </div>
        </div>
      </template>

      <div class="search-bar">
        <CompatInput
          v-model="searchKeyword"
          placeholder="搜索设备编号/名称"
          prefix-icon="i-lucide-search"
          clearable
          style="width: 280px"
          @keyup.enter="handleSearch"
        />
        <CompatButton type="primary" icon="i-lucide-search" @click="handleSearch">搜索</CompatButton>
        <CompatButton icon="i-lucide-refresh-cw" @click="handleRefresh">重置</CompatButton>
      </div>

      <CompatTable :data="tableData" :loading="loading" empty-text="暂无数据" stripe border class="flex-1" style="width: 100%">
        <CompatTableColumn prop="equipmentCode" label="设备编号" min-width="180" class-name="whitespace-nowrap" />
        <CompatTableColumn prop="name" label="设备名称" min-width="160" show-overflow-tooltip />
        <CompatTableColumn prop="model" label="型号" min-width="120" show-overflow-tooltip />
        <CompatTableColumn prop="location" label="位置" min-width="150" show-overflow-tooltip />
        <CompatTableColumn prop="status" label="状态" width="100" align="center">
          <template #default="{ row }">
            <CompatTag :type="getStatusType(row.status)" size="small">
              {{ getStatusText(row.status) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="lastMaintenanceDate" label="上次维护" width="120" class-name="whitespace-nowrap" />
        <CompatTableColumn label="操作" width="320" fixed="right" align="center">
          <template #default="{ row }">
            <div class="inline-flex items-center justify-center gap-2 whitespace-nowrap">
              <CompatButton type="primary" link size="small" @click="handleView(row)">查看</CompatButton>
              <CompatButton type="primary" link size="small" data-testid="equipment-sop-button" @click="openSop(row)">SOP 文件</CompatButton>
              <CompatButton v-if="canWrite" type="primary" link size="small" @click="handleMaintenance(row)">维护</CompatButton>
              <CompatButton v-if="canWrite" type="primary" link size="small" icon="i-lucide-pencil" @click="handleEdit(row)">编辑</CompatButton>
              <CompatButton v-if="canWrite" type="danger" link size="small" icon="i-lucide-trash-2" @click="handleDelete(row)">删除</CompatButton>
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

    <SopFilesDrawer
      v-if="sopRow"
      v-model="sopDrawerVisible"
      entity-type="EQUIPMENT"
      :entity-id="String(sopRow.id)"
      :target-name="String(sopRow.name ?? sopRow.equipmentName ?? sopRow.equipmentCode ?? '')"
      :can-write="canWrite"
      :factory-id="factoryId"
    />

    <CompatDialog v-model="formDialogVisible" :title="dialogTitle" width="600px" destroy-on-close>
      <CompatForm :model="form" label-width="100px">
        <CompatFormItem label="设备编号" required>
          <CompatInput v-model="form.equipmentCode" placeholder="如 EQ001" :disabled="!!editingId" class="w-full" />
        </CompatFormItem>
        <CompatFormItem label="设备名称" required>
          <CompatInput v-model="form.name" placeholder="如 卤煮锅 1 号 / 真空包装机" class="w-full" />
        </CompatFormItem>
        <CompatFormItem label="型号">
          <CompatInput v-model="form.model" placeholder="如 LZG-200L" class="w-full" />
        </CompatFormItem>
        <CompatFormItem label="生产厂商">
          <CompatInput v-model="form.manufacturer" placeholder="如 苏泊尔" class="w-full" />
        </CompatFormItem>
        <CompatFormItem label="位置">
          <CompatInput v-model="form.location" placeholder="如 一楼车间 A 区" class="w-full" />
        </CompatFormItem>
        <CompatFormItem label="状态">
          <CompatSelect v-model="form.status" class="w-full">
            <CompatOption :label="t('production.equipmentStatus.IDLE')" value="IDLE" />
            <CompatOption :label="t('production.equipmentStatus.RUNNING')" value="RUNNING" />
            <CompatOption :label="t('production.equipmentStatus.MAINTENANCE')" value="MAINTENANCE" />
            <CompatOption :label="t('production.equipmentStatus.FAULT')" value="FAULT" />
            <CompatOption :label="t('production.equipmentStatus.OFFLINE')" value="OFFLINE" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="维护间隔(天)">
          <CompatInputNumber
            v-model="form.maintenanceIntervalDays"
            :min="1"
            :precision="0"
            class="w-full"
            placeholder="不填则不进入待维护提醒"
          />
        </CompatFormItem>
        <CompatFormItem label="备注">
          <CompatInput v-model="form.notes" type="textarea" :rows="2" class="w-full" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="formDialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="submitting" @click="handleSave">保存</CompatButton>
      </template>
    </CompatDialog>

    <CompatDialog v-model="detailVisible" title="设备详情" width="500px">
      <ClayIllustration v-if="deviceArt" :name="deviceArt" :width="160" :height="120" class="mx-auto mb-3" />
      <CompatDescriptions :column="1" border>
        <CompatDescriptionsItem label="设备编号">{{ detailData.equipmentCode || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="设备名称">{{ detailData.name || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="型号">{{ detailData.model || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="位置">{{ detailData.location || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="状态">
          <CompatTag :type="getStatusType(detailData.status as string)" size="small">
            {{ getStatusText(detailData.status as string) }}
          </CompatTag>
        </CompatDescriptionsItem>
        <CompatDescriptionsItem label="上次维护">{{ detailData.lastMaintenanceDate || '-' }}</CompatDescriptionsItem>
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
