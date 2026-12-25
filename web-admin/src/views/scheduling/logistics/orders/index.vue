<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import {
  CompatAlert,
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInputNumber,
  CompatOption,
  CompatPagination,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useSchedulingFeedback } from '../../schedulingFeedback';
import type { LocationStatus, LogisticsDeliveryOrder } from '@/api/logistics';
import { useAuthStore } from '@/store/modules/auth';
import { useLogisticsScheduling } from '../useLogisticsScheduling';

const { notify } = useSchedulingFeedback();

const state = useLogisticsScheduling();
const authStore = useAuthStore();
const router = useRouter();

interface IdentitySnapshot {
  key: string;
  factoryId: string;
  actorId: string;
  role: string;
}

const identityKey = computed(() => {
  const factoryId = authStore.factoryId || '';
  const actorId = String(authStore.user?.id || '');
  const role = authStore.currentRole || '';
  return factoryId && actorId && role ? `${factoryId}:${actorId}:${role}` : '';
});

function captureIdentity(): IdentitySnapshot | null {
  const factoryId = authStore.factoryId || '';
  const actorId = String(authStore.user?.id || '');
  const role = authStore.currentRole || '';
  if (!factoryId || !actorId || !role) return null;
  return { key: `${factoryId}:${actorId}:${role}`, factoryId, actorId, role };
}

function identityStillCurrent(identity: IdentitySnapshot): boolean {
  return identityKey.value === identity.key;
}

const selectedBatchId = ref<string | null>(null);
const currentPage = ref(1); // UI 侧 1-based，调用后端时转 0-based
const pageSize = ref(20);

const locationStatusMeta: Record<LocationStatus, { label: string; type: 'success' | 'info' | 'warning' }> = {
  RESOLVED: { label: '已定位', type: 'success' },
  UNRESOLVED: { label: '待定位', type: 'info' },
  OUT_OF_BOUNDS: { label: '超出范围', type: 'warning' },
};

const rows = computed(() => state.ordersPage.value?.content ?? []);
const total = computed(() => state.ordersPage.value?.totalElements ?? 0);

watch(selectedBatchId, async (batchId) => {
  currentPage.value = 1;
  const identity = captureIdentity();
  if (!identity || !batchId) return;
  const loadOrdersPage = state.loadOrdersPage;
  await loadOrdersPage(batchId, 0, pageSize.value);
  if (!identityStillCurrent(identity) || selectedBatchId.value !== batchId) return;
});

async function handlePageChange(nextPage: number): Promise<void> {
  const identity = captureIdentity();
  if (!identity || !selectedBatchId.value) return;
  const batchId = selectedBatchId.value;
  currentPage.value = nextPage;
  const loadOrdersPage = state.loadOrdersPage;
  await loadOrdersPage(batchId, nextPage - 1, pageSize.value);
  if (!identityStillCurrent(identity)) return;
}

async function handleSizeChange(nextSize: number): Promise<void> {
  const identity = captureIdentity();
  if (!identity || !selectedBatchId.value) return;
  const batchId = selectedBatchId.value;
  pageSize.value = nextSize;
  currentPage.value = 1;
  const loadOrdersPage = state.loadOrdersPage;
  await loadOrdersPage(batchId, 0, nextSize);
  if (!identityStillCurrent(identity)) return;
}

function goToWorkbench(): void {
  router.push('/scheduling/logistics/workbench');
}

async function downloadTemplate(): Promise<void> {
  const identity = captureIdentity();
  if (!identity) return;
  const download = state.downloadTemplate;
  await download();
  if (!identityStillCurrent(identity)) return;
}

// ==================== 门店详情 / 补录定位 ====================

const detailVisible = ref(false);
const activeOrder = ref<LogisticsDeliveryOrder | null>(null);
const locationForm = ref<{ longitude: number | null; latitude: number | null }>({ longitude: null, latitude: null });

function openDetail(order: LogisticsDeliveryOrder): void {
  if (!captureIdentity() || !rows.value.some((row) => row.id === order.id)) return;
  activeOrder.value = order;
  locationForm.value = { longitude: order.longitude ?? null, latitude: order.latitude ?? null };
  detailVisible.value = true;
}

async function saveLocation(): Promise<void> {
  const identity = captureIdentity();
  if (!identity || !activeOrder.value || !rows.value.some((row) => row.id === activeOrder.value?.id)) return;
  const orderId = activeOrder.value.id;
  const storeName = activeOrder.value.storeName;
  const { longitude, latitude } = locationForm.value;
  if (longitude === null || latitude === null || Number.isNaN(longitude) || Number.isNaN(latitude)) {
    notify.warning('请输入经度和纬度');
    return;
  }
  const updateLocation = state.updateLocation;
  const ok = await updateLocation(orderId, longitude, latitude);
  if (!identityStillCurrent(identity)) return;
  if (ok) {
    notify.success(`已更新 ${storeName} 的定位`);
    activeOrder.value = rows.value.find((row) => row.id === orderId) ?? activeOrder.value;
  }
}

function clearLocalScopeState(): void {
  selectedBatchId.value = null;
  currentPage.value = 1;
  detailVisible.value = false;
  activeOrder.value = null;
  locationForm.value = { longitude: null, latitude: null };
}

let scopeLoadVersion = 0;
watch(identityKey, () => {
  scopeLoadVersion += 1;
  clearLocalScopeState();
}, { flush: 'sync' });
watch(identityKey, async () => {
  const version = scopeLoadVersion;
  if (version === 0) clearLocalScopeState();
  const identity = captureIdentity();
  if (!identity) return;
  const loadBatches = state.loadBatches;
  await loadBatches();
  if (version !== scopeLoadVersion || !identityStillCurrent(identity)) return;
  selectedBatchId.value = state.batches.value[0]?.id ?? null;
}, { immediate: true });
</script>

<template>
  <main class="support-page">
    <header class="page-header">
      <div>
        <h1>门店与订单</h1>
        <p>按导入批次分页查看真实订单，点击门店可查看明细或补录定位。</p>
      </div>
      <div class="header-actions">
        <CompatSelect v-if="state.batches.value.length" v-model="selectedBatchId" placeholder="选择批次" style="width: 220px">
          <CompatOption
            v-for="b in state.batches.value"
            :key="b.id"
            :label="`${b.businessDate} · ${b.batchNumber}（${b.validRows}/${b.totalRows}）`"
            :value="b.id"
          />
        </CompatSelect>
        <CompatButton @click="downloadTemplate">下载导入模板</CompatButton>
        <CompatButton type="primary" @click="goToWorkbench">导入订单</CompatButton>
      </div>
    </header>

    <CompatAlert v-if="state.ordersError.value" type="error" :closable="false" :title="state.ordersError.value" show-icon />

    <UCard v-if="!state.batches.value.length && !state.ordersLoading.value" class="empty-card">
      <p>尚未导入任何订单批次。</p>
      <CompatButton type="primary" @click="goToWorkbench">前往导入订单</CompatButton>
    </UCard>

    <UCard v-else>
      <CompatTable :loading="state.ordersLoading.value" :data="rows" stripe row-key="id" class="orders-table" @row-click="openDetail">
        <CompatTableColumn prop="storeCode" label="门店编码" min-width="110" />
        <CompatTableColumn prop="storeName" label="门店名称" min-width="160" />
        <CompatTableColumn prop="address" label="配送地址" min-width="240" show-overflow-tooltip />
        <CompatTableColumn prop="pieces" label="件数" min-width="80" />
        <CompatTableColumn prop="boxes" label="箱数" min-width="80" />
        <CompatTableColumn label="重量" min-width="100"><template #default="{ row }">{{ row.weightKg }} kg</template></CompatTableColumn>
        <CompatTableColumn label="体积" min-width="100"><template #default="{ row }">{{ row.volumeCbm }} m³</template></CompatTableColumn>
        <CompatTableColumn label="定位状态" min-width="110">
          <template #default="{ row }">
            <CompatTag :type="locationStatusMeta[row.locationStatus as LocationStatus].type" effect="plain">
              {{ locationStatusMeta[row.locationStatus as LocationStatus].label }}
            </CompatTag>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <div class="pagination-wrapper">
        <CompatPagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[20, 50, 100]"
          :total="total"
          layout="total, sizes, prev, pager, next"
          @current-change="handlePageChange"
          @size-change="handleSizeChange"
        />
      </div>
    </UCard>

    <CompatDialog v-model="detailVisible" :title="activeOrder?.storeName" width="480px">
      <template v-if="activeOrder">
        <CompatDescriptions :column="2" border size="small">
          <CompatDescriptionsItem label="门店编码">{{ activeOrder.storeCode }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="区域">{{ activeOrder.areaCode || '未设置' }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="配送地址" :span="2">{{ activeOrder.address }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="件数">{{ activeOrder.pieces }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="箱数">{{ activeOrder.boxes }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="重量">{{ activeOrder.weightKg }} kg</CompatDescriptionsItem>
          <CompatDescriptionsItem label="体积">{{ activeOrder.volumeCbm }} m³</CompatDescriptionsItem>
          <CompatDescriptionsItem label="定位状态" :span="2">
            <CompatTag :type="locationStatusMeta[activeOrder.locationStatus].type" effect="plain">
              {{ locationStatusMeta[activeOrder.locationStatus].label }}
            </CompatTag>
          </CompatDescriptionsItem>
        </CompatDescriptions>

        <div class="location-form">
          <p class="location-hint">补录/修正经纬度后将回填定位状态，供地图展示使用。</p>
          <CompatForm label-width="70px" size="small">
            <CompatFormItem label="经度">
              <CompatInputNumber v-model="locationForm.longitude" :precision="6" :step="0.0001" style="width: 100%" />
            </CompatFormItem>
            <CompatFormItem label="纬度">
              <CompatInputNumber v-model="locationForm.latitude" :precision="6" :step="0.0001" style="width: 100%" />
            </CompatFormItem>
          </CompatForm>
        </div>
      </template>
      <template #footer>
        <CompatButton @click="detailVisible = false">关闭</CompatButton>
        <CompatButton type="primary" @click="saveLocation">保存定位</CompatButton>
      </template>
    </CompatDialog>
  </main>
</template>

<style scoped lang="scss">
.support-page { display: grid; gap: 20px; max-width: 1440px; min-height: 100%; padding: 24px; margin: 0 auto; background: var(--cs-surface-subtle); }
.page-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.page-header h1 { margin: 0; color: var(--cs-text); font-size: 24px; }.page-header p { margin: 8px 0 0; color: var(--cs-muted); }.header-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }.orders-table :deep(tbody tr) { cursor: pointer; }
.empty-card { display: grid; gap: 12px; padding: 20px; text-align: center; }
.pagination-wrapper { display: flex; justify-content: flex-end; margin-top: 12px; }
.location-form { margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--cs-border); }
.location-hint { margin: 0 0 10px; color: var(--cs-muted); font-size: 13px; }
@media (max-width: 720px) { .support-page { padding: 16px; }.page-header { flex-direction: column; }.header-actions { width: 100%; } }
</style>
