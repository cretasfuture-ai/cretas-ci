<script setup lang="ts">
import ClayIllustration from '@/components/common/ClayIllustration.vue';
import { useT } from '@/i18n-pilot/useT';

const { t } = useT();
import { ref, computed, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get, post } from '@/api/request';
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
import '@/components/compat/messages.css';

const toast = useToast();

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

interface MaintenanceEquipment {
  id: string;
  code: string;
  name: string;
  type: string;
  location: string;
  status: string;
  lastMaintenanceDate: string;
  nextMaintenanceDate: string;
  daysUntilMaintenance: number;
}

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('equipment'));

const loading = ref(false);
const tableData = ref<MaintenanceEquipment[]>([]);
const pagination = ref({ page: 1, size: 10, total: 0 });
const searchKeyword = ref('');

// 维护对话框
const dialogVisible = ref(false);
const dialogLoading = ref(false);
const maintenanceForm = ref({
  equipmentId: '',
  equipmentName: '',
  maintenanceType: '',
  description: '',
  cost: 0
});

// 统计数据
const statistics = ref({
  needingMaintenance: 0,
  overdue: 0,
  completedThisMonth: 0
});

onMounted(async () => {
  await loadData();
  loadStatistics();
  // Bug fix (module-verify 2026-07-03): 设备列表页"维护"按钮跳到本页时带
  // ?equipmentId=X, 但本页数据源是"待维护"清单 (needing-maintenance API), 跟全量
  // 设备列表不是一回事 — 之前完全不读这个 query param, 快捷跳转是死链。
  // 现在: 若目标设备已在"待维护"清单里, 直接打开维护对话框; 若还没到维护提醒阈值
  // (不在清单里), 单独查详情后仍打开对话框, 允许提前登记一次维护; 查不到则提示 + 清掉参数。
  const targetEquipmentId = route.query.equipmentId ? String(route.query.equipmentId) : '';
  if (targetEquipmentId) {
    await openMaintenanceForEquipmentId(targetEquipmentId);
    router.replace({ query: { ...route.query, equipmentId: undefined } });
  }
});

async function openMaintenanceForEquipmentId(equipmentId: string) {
  const inList = tableData.value.find((row) => String(row.id) === equipmentId);
  if (inList) {
    handleMaintenance(inList);
    return;
  }
  if (!factoryId.value) return;
  try {
    const response = await get(`/${factoryId.value}/equipment/${equipmentId}`);
    if (response.success && response.data) {
      const eq = response.data as { id: string; name?: string; equipmentName?: string };
      handleMaintenance({
        id: String(eq.id),
        code: '', name: eq.name || eq.equipmentName || '', type: '', location: '',
        status: '', lastMaintenanceDate: '', nextMaintenanceDate: '', daysUntilMaintenance: 0,
      });
    } else {
      notify('未找到该设备，请从设备列表重新进入', 'warning');
    }
  } catch (error) {
    console.error('加载设备详情失败:', error);
    notify('未找到该设备，请从设备列表重新进入', 'warning');
  }
}

async function loadData() {
  if (!factoryId.value) return;

  loading.value = true;
  try {
    const response = await get(`/${factoryId.value}/equipment/needing-maintenance`, {
      params: {
        page: pagination.value.page,
        size: pagination.value.size,
        keyword: searchKeyword.value || undefined
      }
    });
    if (response.success && response.data) {
      tableData.value = response.data.content || response.data || [];
      pagination.value.total = response.data.totalElements || tableData.value.length;
    } else if (response.success === false) {
      notify(response.message || '加载数据失败', 'error');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast for ApiError.
    console.error('加载失败:', error);
  } finally {
    loading.value = false;
  }
}

async function loadStatistics() {
  if (!factoryId.value) return;
  try {
    const response = await get(`/${factoryId.value}/equipment/overall-statistics`);
    if (response.success && response.data) {
      const data = response.data as { statusDistribution?: Record<string, number> };
      const statusDist = data.statusDistribution || {};
      statistics.value = {
        needingMaintenance: statusDist.maintenance || 0,
        overdue: 0,
        completedThisMonth: 0
      };
      // Compute overdue from table data if available
      if (tableData.value.length > 0) {
        statistics.value.overdue = tableData.value.filter(
          item => item.daysUntilMaintenance != null && item.daysUntilMaintenance < 0
        ).length;
      }
    } else if (response.success === false) {
      notify(response.message || '加载统计数据失败', 'error');
    }
  } catch (error) {
    // Interceptor already shows specific sticky toast for ApiError.
    console.error('加载统计失败:', error);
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
  loadStatistics();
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

function handleMaintenance(row: MaintenanceEquipment) {
  maintenanceForm.value = {
    equipmentId: row.id,
    equipmentName: row.name,
    maintenanceType: '',
    description: '',
    cost: 0
  };
  dialogVisible.value = true;
}

async function submitMaintenance() {
  if (!maintenanceForm.value.maintenanceType || !maintenanceForm.value.description) {
    notify('请填写完整信息', 'warning');
    return;
  }

  dialogLoading.value = true;
  try {
    const response = await post(`/${factoryId.value}/equipment/${maintenanceForm.value.equipmentId}/maintenance`, {
      maintenanceType: maintenanceForm.value.maintenanceType,
      description: maintenanceForm.value.description,
      cost: maintenanceForm.value.cost
    });
    if (response.success) {
      notify('维护记录已提交', 'success');
      dialogVisible.value = false;
      loadData();
      loadStatistics();
    } else {
      notify(response.message || '提交失败', 'error');
    }
  } catch (error) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', error);
  } finally {
    dialogLoading.value = false;
  }
}

// ==================== View ====================
const viewDialogVisible = ref(false);
const viewEquipment = ref<MaintenanceEquipment | null>(null);

function handleView(row: MaintenanceEquipment) {
  viewEquipment.value = row;
  viewDialogVisible.value = true;
}

// 🔴 2026-08-28 逐屏走查: 「紧急程度」列实拍显示 **`undefined 天后`**。
//
// 真因: 模板读 `row.daysUntilMaintenance`, 而后端**从不产出这个字段**
// (Java + Python 全库 grep, 驼峰和 snake 都没有) ⇒ `undefined`
// 进了模板字符串 → `` `${undefined} 天后` `` → 屏上那五个英文字母。
//
// ▎JS 的模板字符串**不会**因为值是 undefined 就报错, 它会老老实实把
// ▎「undefined」这个词打给用户。⛔ 参数类型写 `number` 挡不住 —— 运行时没有类型。
//
// ⇒ 签名改成 `number | null | undefined`, 算不出来就说算不出来。
function getUrgencyType(days: number | null | undefined) {
  if (days == null) return 'info';
  if (days < 0) return 'danger';
  if (days <= 7) return 'warning';
  return 'info';
}

function getUrgencyText(days: number | null | undefined) {
  // ⛔ 不要回落成「0 天后」或空串: 「今天就要维护」和「不知道哪天维护」
  //   对设备主管是两件完全不同的事。
  if (days == null) return '未排期';
  if (days < 0) return `已逾期 ${Math.abs(days)} 天`;
  if (days === 0) return '今日需维护';
  return `${days} 天后`;
}
</script>

<template>
  <div class="page-wrapper">
    <!-- 统计卡片 -->
    <div class="statistics-row">
      <UCard class="stat-card warning">
        <div class="stat-content">
          <div class="stat-value">{{ statistics.needingMaintenance }}</div>
          <div class="stat-label">待维护设备</div>
        </div>
      </UCard>
      <UCard class="stat-card danger">
        <div class="stat-content">
          <div class="stat-value">{{ statistics.overdue }}</div>
          <div class="stat-label">逾期未维护</div>
        </div>
      </UCard>
      <UCard class="stat-card success">
        <div class="stat-content">
          <div class="stat-value">{{ statistics.completedThisMonth }}</div>
          <div class="stat-label">本月已完成</div>
        </div>
      </UCard>
    </div>

    <UCard class="page-card" :ui="{ header: 'px-5 py-4 border-b border-[var(--cs-border)]', body: 'flex flex-1 flex-col p-5' }">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">设备维护</span>
            <span class="data-count">共 {{ pagination.total }} 台需维护</span>
          </div>
        </div>
      </template>

      <div class="search-bar">
        <CompatInput
          v-model="searchKeyword"
          placeholder="搜索设备名称/编号"
          prefix-icon="i-lucide-search"
          clearable
          style="width: 280px"
          @keyup.enter="handleSearch"
        />
        <CompatButton type="primary" icon="i-lucide-search" @click="handleSearch">搜索</CompatButton>
        <CompatButton icon="i-lucide-refresh-cw" @click="handleRefresh">重置</CompatButton>
      </div>

      <CompatTable :data="tableData" :loading="loading" :empty-text="t('common.emptyTable')" stripe border class="flex-1" style="width: 100%">
        <template #empty>
          <ClayIllustration class="mx-auto" name="empty-equipment" :width="96" :height="96" />
          <div>{{ t('common.emptyTable') }}</div>
        </template>
        <CompatTableColumn prop="code" label="设备编号" min-width="160" class-name="whitespace-nowrap" />
        <CompatTableColumn prop="name" label="设备名称" min-width="150" show-overflow-tooltip />
        <CompatTableColumn prop="type" label="设备类型" width="120" />
        <CompatTableColumn prop="location" label="位置" width="150" />
        <CompatTableColumn prop="lastMaintenanceDate" label="上次维护" width="120" />
        <CompatTableColumn prop="nextMaintenanceDate" label="下次维护" width="120" />
        <CompatTableColumn label="紧急程度" width="120" align="center">
          <template #default="{ row }">
            <CompatTag :type="getUrgencyType(row.daysUntilMaintenance)" size="small">
              {{ getUrgencyText(row.daysUntilMaintenance) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="status" label="设备状态" width="100" align="center">
          <template #default="{ row }">
            <CompatTag :type="row.status === 'RUNNING' ? 'success' : 'warning'" size="small">
              {{ row.status === 'RUNNING' ? '运行中' : '停机' }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="180" fixed="right" align="center">
          <template #default="{ row }">
            <div class="inline-flex items-center justify-center gap-1.5 whitespace-nowrap">
              <CompatButton type="primary" link size="small" @click="handleView(row)">查看</CompatButton>
              <CompatButton
                v-if="canWrite"
                type="success"
                link
                size="small"
                icon="i-lucide-wrench"
                @click="handleMaintenance(row)"
              >记录维护</CompatButton>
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

    <!-- 查看详情 -->
    <CompatDialog v-model="viewDialogVisible" title="设备详情" width="500px" destroy-on-close>
      <CompatDescriptions v-if="viewEquipment" :column="1" border>
        <CompatDescriptionsItem label="设备编号">{{ viewEquipment.code }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="设备名称">{{ viewEquipment.name }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="设备类型">{{ viewEquipment.type }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="位置">{{ viewEquipment.location || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="设备状态">
          <CompatTag :type="viewEquipment.status === 'RUNNING' ? 'success' : 'warning'" size="small">
            {{ viewEquipment.status === 'RUNNING' ? '运行中' : '停机' }}
          </CompatTag>
        </CompatDescriptionsItem>
        <CompatDescriptionsItem label="上次维护">{{ viewEquipment.lastMaintenanceDate || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="下次维护">{{ viewEquipment.nextMaintenanceDate || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="紧急程度">
          <CompatTag :type="getUrgencyType(viewEquipment.daysUntilMaintenance)" size="small">
            {{ getUrgencyText(viewEquipment.daysUntilMaintenance) }}
          </CompatTag>
        </CompatDescriptionsItem>
      </CompatDescriptions>
    </CompatDialog>

    <!-- 维护记录对话框 -->
    <CompatDialog v-model="dialogVisible" title="记录维护" width="500px" :close-on-click-modal="false">
      <CompatForm :model="maintenanceForm" label-width="100px">
        <CompatFormItem label="设备名称">
          <CompatInput v-model="maintenanceForm.equipmentName" disabled class="w-full" />
        </CompatFormItem>
        <CompatFormItem label="维护类型" required>
          <CompatSelect v-model="maintenanceForm.maintenanceType" placeholder="选择维护类型" class="w-full">
            <CompatOption label="日常保养" value="ROUTINE" />
            <CompatOption label="预防性维护" value="PREVENTIVE" />
            <CompatOption label="故障维修" value="CORRECTIVE" />
            <CompatOption label="紧急维修" value="EMERGENCY" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="维护描述" required>
          <CompatInput v-model="maintenanceForm.description" type="textarea" :rows="3" placeholder="请描述维护内容" class="w-full" />
        </CompatFormItem>
        <CompatFormItem label="维护费用">
          <CompatInputNumber v-model="maintenanceForm.cost" :min="0" :precision="2" class="w-full" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="dialogLoading" @click="submitMaintenance">提交</CompatButton>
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
  gap: 16px;
}

.statistics-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}

.stat-card {
  .stat-content {
    text-align: center;
    padding: 8px 0;
  }

  .stat-value {
    font-size: 28px;
    font-weight: 600;
    color: var(--cs-primary);
  }

  .stat-label {
    font-size: 14px;
    color: var(--cs-muted);
    margin-top: 8px;
  }

  &.warning .stat-value {
    color: var(--cs-warning);
  }

  &.danger .stat-value {
    color: var(--cs-danger);
  }

  &.success .stat-value {
    color: var(--cs-success);
  }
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
