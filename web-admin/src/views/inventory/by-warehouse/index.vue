<script setup lang="ts">
import { useFinishedGoodsDisplay } from '@/utils/finishedGoodsDisplay';
const { stockLabel, stockHelp } = useFinishedGoodsDisplay();
import HeldBatchLinks from '@/components/HeldBatchLinks.vue';
import { heldBatches, type HeldBatch } from '@/utils/finishedGoodsDisplay';
const stockNotices = ref<HeldBatch[]>([]);
/**
 * 分仓库存查询 (PR #309 B2=B, 2026-05-11)
 *
 * 客户需求: 工厂多仓库 + 跨工厂可见 — 用户切换 (factory × warehouse) 查询
 * 当前快照库存 (原料 / 成品)。
 *
 * Multi-tenancy 保护 (backend-enforced):
 * - factoryId dropdown 数据源: GET /api/mobile/{path-factoryId}/factories/network
 *   (PR #314 C2) — 只返回当前用户可见的工厂网络。
 * - 查询时 backend 校验 targetFactoryId ∈ network, 拒绝越权访问。
 *
 * NOTE: 这里不是 A5 跨工厂 sales aggregation (那个 feature-flag 灰度)。
 * 这是 read-only 单工厂查询的 dropdown — 一次只看一个工厂的库存。
 */
import { finishedGoodsAvailable, sampledQuantity } from '@/utils/finishedGoodsBalance';
import { ref, computed, watch, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { get } from '@/api/request';
import { useInventoryFeedback } from '../inventoryFeedback';
import {
  CompatAlert,
  CompatButton,
  CompatInput,
  CompatOption,
  CompatRadioButton,
  CompatRadioGroup,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
  CompatTabPane,
  CompatTabs,
  CompatTag,
  CompatTooltip,
} from '@/components/compat';
// 2026-07-02 fix: warehouseDisplayName now shows the warehouse's real DB
// `name` (customer-configured) instead of a hardcoded WH-WKS/WH-LOG label —
// see utils/warehouse.ts for the LIUSHANMEN "同仓库多名字" incident.
import { warehouseDisplayName } from '@/utils/warehouse';
import { localizedUnit } from '@/utils/localizedUnit';
import { resolveWarehouseInventoryEmpty } from './warehouseInventoryEmptyState';
import { aggregateInventory, isCompleteInventory, numericQuantity } from './inventoryAggregation';
import { formatAmount, fmtQty } from '@/utils/tableFormatters';
import { toUtcDateString } from '@/utils/dateFormat';
import { relativeRange } from '@/utils/listFilters';
import { i18n } from '@/i18n';
import { useT } from '@/i18n-pilot/useT';

const { t } = i18n.global;
const { t: tAging } = useT();
const { notify } = useInventoryFeedback();
const authStore = useAuthStore();
const ownFactoryId = computed(() => authStore.factoryId);
const priceVisible = ref(false);

async function readPriceVisibility(): Promise<boolean> {
  const factoryId = ownFactoryId.value;
  if (!factoryId) return false;
  try {
    const response = await get<boolean>(`/${encodeURIComponent(factoryId)}/permissions/current/price-visibility`);
    return factoryId === ownFactoryId.value && response.success === true && response.data === true;
  } catch {
    return false;
  }
}

// ==================== 工厂下拉 ====================

interface FactoryNetworkEntry {
  factoryId: string;
  factoryName: string;
}

const factoryOptions = ref<FactoryNetworkEntry[]>([]);
const selectedFactoryId = ref('');
const factoryLoading = ref(false);

async function loadFactoryNetwork() {
  if (!ownFactoryId.value) return;
  factoryLoading.value = true;
  try {
    const resp = await get<FactoryNetworkEntry[]>(
      `/${ownFactoryId.value}/factories/network`
    );
    if (resp.success && Array.isArray(resp.data)) {
      factoryOptions.value = resp.data;
      // Default: user's own factory
      if (!selectedFactoryId.value) {
        selectedFactoryId.value = ownFactoryId.value;
      }
    } else if (resp.success === false) {
      notify.error(resp.message || tAging('warehouse.byWarehouse.err.loadFactories'));
    }
  } catch (e) {
    console.error('加载工厂网络失败:', e);
  } finally {
    factoryLoading.value = false;
  }
}

// ==================== 仓库下拉 ====================

interface FactoryWarehouse {
  id: string;
  factoryId: string;
  code: string;
  name: string;
  type: string;
  isActive: boolean;
}

const warehouseOptions = ref<FactoryWarehouse[]>([]);
const selectedWarehouseId = ref('');
const warehouseLoading = ref(false);

async function loadWarehouses(factoryId: string, isCurrentFactory: () => boolean) {
  if (!ownFactoryId.value) return;
  warehouseLoading.value = true;
  try {
    const isCrossFactory = factoryId !== ownFactoryId.value;
    const url = isCrossFactory
      ? `/${ownFactoryId.value}/inventory/warehouses?targetFactoryId=${encodeURIComponent(factoryId)}`
      : `/${ownFactoryId.value}/factory/warehouses`;
    const resp = await get<FactoryWarehouse[]>(url);
    if (!isCurrentFactory()) return;
    if (resp.success && Array.isArray(resp.data)) {
      warehouseOptions.value = resp.data.filter((w) => w.isActive !== false);
      // Default: WH-LOG (总仓) if available, else first
      const defaultWh =
        warehouseOptions.value.find((w) => w.code === 'WH-LOG') ||
        warehouseOptions.value[0];
      selectedWarehouseId.value = defaultWh ? defaultWh.id : '';
    } else if (resp.success === false) {
      notify.error(resp.message || tAging('warehouse.byWarehouse.err.loadWarehouses'));
      warehouseOptions.value = [];
      selectedWarehouseId.value = '';
    }
  } catch (e) {
    if (!isCurrentFactory()) return;
    console.error('加载仓库失败:', e);
    warehouseOptions.value = [];
    selectedWarehouseId.value = '';
  } finally {
    if (isCurrentFactory()) warehouseLoading.value = false;
  }
}

// ==================== 库存数据 ====================

interface MaterialBatchRow {
  ownership?: string;
  ownerCustomerId?: string;
  id: string;
  batchNumber: string;
  materialCode?: string;
  materialName?: string;
  materialTypeId?: string;
  currentQuantity?: number;
  /**
   * 报工在途、尚未结单的预扣消耗量 (缺陷 A, 2026-09-02)。仅本页请求的
   * WarehouseInventoryController#queryByWarehouse 填充; undefined/null = 未知,
   * 按 0 处理(即 可用 == 账面)。⛔ 不要拿它覆盖 currentQuantity —— 两个数各自
   * 都对(账面 vs 可投料), 合并会丢信息量, 必须并排显示且各自标清口径。
   */
  unsettledConsumption?: number | null;
  receiptQuantity?: number;
  quantityUnit?: string;
  unit?: string;
  warehouseCode?: string;
  warehouseName?: string;
  warehouseId?: string;
  receiptDate?: string | null;
  expireDate?: string;
  expirationDate?: string;
  expiryDate?: string;
  storageLocation?: string;
  status?: string;
  supplierName?: string;
  unitPrice?: number;
}

interface FinishedGoodsRow {
  ownership?: string;
  ownerCustomerId?: string;
  unitCost?: number;
  id: string;
  batchNumber: string;
  productName?: string;
  productTypeId?: string;
  producedQuantity?: number;
  shippedQuantity?: number;
  sampleConsumedQuantity?: number;
  reservedQuantity?: number;
  unit?: string;
  warehouseId?: string;
  expireDate?: string;
  productionDate?: string;
  storageLocation?: string;
  status?: string;
  unitPrice?: number;
}

interface InventoryByWarehouseData {
  factoryId: string;
  warehouseId: string;
  warehouseCode: string;
  warehouseName: string;
  warehouseType?: string;
  materials: MaterialBatchRow[];
  products: FinishedGoodsRow[];
  finishedGoodsInboundDates?: Record<string, { warehouseDate?: string | null; originalDate?: string | null }>;
  materialCount: number;
  productCount: number;
}

const loading = ref(false);
const data = ref<InventoryByWarehouseData | null>(null);
const activeTab = ref('materials');
const keywordFilter = ref('');
const viewMode = ref('summary');
const inventoryError = ref('');
const exporting = ref(false);
const receiptAgeAsOf = computed(() => data.value ? Date.parse(relativeRange('today').from) : NaN);

const aggregateRows = computed(() => {
  const snapshot = data.value;
  if (!snapshot) return [];
  const scope = { factoryId: snapshot.factoryId, warehouseId: snapshot.warehouseId };
  return activeTab.value === 'products'
    ? aggregateInventory(filteredProducts.value.map((row) => {
      const quantity = numericQuantity(row.producedQuantity);
      const shipped = numericQuantity(row.shippedQuantity);
      const reserved = numericQuantity(row.reservedQuantity);
      const ledger = quantity == null || shipped == null ? null : quantity - shipped - sampledQuantity(row);
      const price = numericQuantity(row.unitCost);
      return { ...scope, id: row.id, itemId: row.productTypeId, name: row.productName,
        unit: row.unit, status: row.status, ownership: row.ownership, ownerCustomerId: row.ownerCustomerId, quantity: ledger,
        available: ledger == null || reserved == null ? null : ledger - reserved,
        value: ledger == null || price == null ? null : ledger * price };
    }))
    : aggregateInventory(filteredMaterials.value.map((row) => {
      const quantity = numericQuantity(row.currentQuantity);
      const price = numericQuantity(row.unitPrice);
      return { ...scope, id: row.id, itemId: row.materialTypeId, name: row.materialName, code: row.materialCode,
        unit: row.quantityUnit || row.unit, status: row.status, ownership: row.ownership, ownerCustomerId: row.ownerCustomerId, quantity,
        available: quantity == null ? null : Math.max(0, quantity - (numericQuantity(row.unsettledConsumption) ?? 0)),
        value: quantity == null || price == null ? null : quantity * price };
    }));
});

const canExportFinishedSummary = computed(() =>
  activeTab.value === 'products' && viewMode.value === 'summary'
  && !loading.value && !exporting.value && aggregateRows.value.length > 0
  && data.value?.factoryId === selectedFactoryId.value
  && data.value?.warehouseId === selectedWarehouseId.value,
);

async function exportFinishedSummary() {
  const snapshot = data.value;
  if (!snapshot || !canExportFinishedSummary.value) return;
  const rows = aggregateRows.value;
  exporting.value = true;
  try {
    const xlsx = await import('xlsx');
    if (snapshot !== data.value || rows !== aggregateRows.value || activeTab.value !== 'products'
      || viewMode.value !== 'summary' || snapshot.factoryId !== selectedFactoryId.value
      || snapshot.warehouseId !== selectedWarehouseId.value) return;
    const canViewPrice = await readPriceVisibility();
    if (snapshot !== data.value || rows !== aggregateRows.value || activeTab.value !== 'products'
      || viewMode.value !== 'summary' || snapshot.factoryId !== selectedFactoryId.value
      || snapshot.warehouseId !== selectedWarehouseId.value) return;
    priceVisible.value = canViewPrice;
    const columns = ['factory', 'warehouse', 'product', 'unit', 'status', 'ownership', 'owner', 'batches', 'quantity', 'available'];
    if (canViewPrice) columns.push('value');
    const workbook = xlsx.utils.book_new();
    const sheet = xlsx.utils.aoa_to_sheet([
      columns.map(column => t(`warehouse.finishedSummaryExport.${column}`)),
      ...rows.map(row => [
        row.factoryId, snapshot.warehouseCode, row.name ?? row.itemId, localizedUnit(row.unit),
        stockLabel(row.status), stockLabel(row.ownership), row.ownerCustomerId, row.batchCount, row.quantity, row.available,
        ...(canViewPrice ? [row.value] : []),
      ]),
    ]);
    xlsx.utils.book_append_sheet(workbook, sheet);
    xlsx.writeFile(workbook, `finished-inventory_${snapshot.factoryId}_${snapshot.warehouseCode}.xlsx`);
  } catch {
    notify.error({ message: t('warehouse.finishedSummaryExport.failed'), duration: 0, showClose: true });
  } finally {
    exporting.value = false;
  }
}

let inventoryRequest = 0;
async function loadInventory() {
  const requestId = ++inventoryRequest;
  const factoryId = selectedFactoryId.value;
  const warehouseId = selectedWarehouseId.value;
  if (!ownFactoryId.value || !factoryId || !warehouseId) {
    return;
  }
  const isCurrentRequest = () => requestId === inventoryRequest
    && factoryId === selectedFactoryId.value && warehouseId === selectedWarehouseId.value;
  loading.value = true;
  inventoryError.value = '';
  data.value = null;
  try {
    const url =
      `/${ownFactoryId.value}/inventory/by-warehouse?` +
      `targetFactoryId=${encodeURIComponent(factoryId)}` +
      `&warehouseId=${encodeURIComponent(warehouseId)}`;
    const resp = await get<InventoryByWarehouseData>(url);
    if (!isCurrentRequest()) return;
    if (resp.success && resp.data) {
      if (resp.data.factoryId !== factoryId || resp.data.warehouseId !== warehouseId
        || !Array.isArray(resp.data.materials) || !Array.isArray(resp.data.products)
        || !isCompleteInventory(resp.data.materials, resp.data.materialCount)
        || !isCompleteInventory(resp.data.products, resp.data.productCount)) {
        throw new Error(tAging('warehouse.byWarehouse.err.incomplete'));
      }
      stockNotices.value = heldBatches(resp);
      data.value = resp.data;
    } else if (resp.success === false) {
      inventoryError.value = resp.message || tAging('warehouse.byWarehouse.err.query');
      notify.error(resp.message || tAging('warehouse.byWarehouse.err.query'));
      data.value = null;
    }
  } catch (e) {
    if (!isCurrentRequest()) return;
    inventoryError.value = e instanceof Error ? e.message : tAging('warehouse.byWarehouse.err.query');
    console.error('查询库存失败:', e);
    data.value = null;
  } finally {
    if (requestId === inventoryRequest) loading.value = false;
  }
}

// ==================== 过滤后的展示数据 ====================

const filteredMaterials = computed<MaterialBatchRow[]>(() => {
  if (!data.value) return [];
  const kw = keywordFilter.value.trim().toLowerCase();
  if (!kw) return data.value.materials;
  return data.value.materials.filter((r) => {
    const name = (r.materialName || '').toLowerCase();
    const code = (r.materialCode || '').toLowerCase();
    const bn = (r.batchNumber || '').toLowerCase();
    return name.includes(kw) || code.includes(kw) || bn.includes(kw);
  });
});

const filteredProducts = computed<FinishedGoodsRow[]>(() => {
  if (!data.value) return [];
  const kw = keywordFilter.value.trim().toLowerCase();
  if (!kw) return data.value.products;
  return data.value.products.filter((r) => {
    const name = (r.productName || '').toLowerCase();
    const bn = (r.batchNumber || '').toLowerCase();
    return name.includes(kw) || bn.includes(kw);
  });
});

// 过期日期高亮 (与 /warehouse/inventory 风格一致)
function getExpireDateClass(row: { expireDate?: string; expirationDate?: string; expiryDate?: string }): string {
  const dateStr = row.expireDate || row.expirationDate || row.expiryDate;
  if (!dateStr) return '';
  const expDate = new Date(dateStr);
  const now = new Date();
  const diffDays = Math.ceil((expDate.getTime() - now.getTime()) / (1000 * 60 * 60 * 24));
  if (diffDays < 0) return 'expire-expired';
  if (diffDays <= 30) return 'expire-danger';
  if (diffDays <= 60) return 'expire-warning';
  return '';
}

const STATUS_TYPES: Record<string, '' | 'success' | 'info' | 'warning' | 'danger'> = {
  AVAILABLE: 'success',
  IN_STOCK: 'success',
  FRESH: '',
  FROZEN: 'info',
  RESERVED: 'warning',
  INSPECTING: 'warning',
  DEPLETED: 'info',
  USED_UP: 'info',
  EXPIRED: 'danger',
  SCRAPPED: 'danger',
};

function getStatusType(status?: string) {
  if (!status) return 'info' as const;
  return STATUS_TYPES[status] ?? 'info';
}

function getStatusText(status?: string) {
  if (!status) return '-';
  return status in STATUS_TYPES ? tAging(`warehouse.byWarehouse.status.${status}`) : status;
}

// 可用数量 (成品: produced - shipped - 抽样消耗 - reserved)
function getProductAvailable(row: FinishedGoodsRow): number {
  return finishedGoodsAvailable(row);
}

// ==================== 原料「账面 / 可用」两个数 (缺陷 A, 2026-09-02) ====================
//
// LIUSHANMEN 生产实测: 同一批次 1399, 分仓库存查询显示「当前数量」5900kg,
// 报工投料区「生产仓可用」显示 5800kg —— 两个数都对: 5900 是账面(未结单),
// 5800 是可投料量(已减报工在途预扣)。旧版列头只写「当前数量」不说口径,
// 工人拿账面数去投料会短 100kg。⛔ 不把一个数改成另一个 —— 那会丢信息量,
// 这里改成并排显示两个数, 各自标清口径 (账面 / 可用)。
//
// currentQuantity(账面) 由后端 currentQuantity 直接下发 (= receipt-used-reserved,
// reserved 目前恒 0, 报工不写这一列)。unsettledConsumption(报工在途未结单预扣)
// 只有 WarehouseInventoryController#queryByWarehouse 这个端点会填充 (读 material_
// consumptions, interim_settled_at IS NULL), 与报损/调拨弹窗同一口径, 未知时按 0
// 处理 —— 此时账面==可用, 而不是隐藏可用列 (阳性对照要求两者都显示且相等)。

/** 账面数量: 后端 currentQuantity, 缺失时返回 null (不猜)。 */
function getMaterialLedgerQty(row: MaterialBatchRow): number | null {
  return row.currentQuantity == null ? null : Number(row.currentQuantity);
}

function getReceiptAge(receiptDate?: string | null): number | null {
  if (!receiptDate || !/^\d{4}-\d{2}-\d{2}$/.test(receiptDate)) return null;
  const receiptTime = Date.parse(receiptDate);
  const today = receiptAgeAsOf.value;
  if (!Number.isFinite(receiptTime) || toUtcDateString(new Date(receiptTime)) !== receiptDate
    || receiptTime > today) return null;
  return (today - receiptTime) / 86_400_000;
}

function finishedGoodsAge(batchId: string, date: 'warehouseDate' | 'originalDate'): number | string {
  return getReceiptAge(data.value?.finishedGoodsInboundDates?.[batchId]?.[date]) ?? tAging('warehouse.inventoryAging.unavailable');
}

/** 可用数量 = 账面 − 报工在途未结单预扣, clamp ≥ 0 (与 wastage-reports「货架实物」同一口径)。 */
function getMaterialAvailableQty(row: MaterialBatchRow): number | null {
  const ledger = getMaterialLedgerQty(row);
  if (ledger == null) return null;
  const unsettled = Number(row.unsettledConsumption) || 0;
  const available = ledger - unsettled;
  return available < 0 ? 0 : available;
}

// ==================== 空态文案 (缺陷 B, 2026-09-02) ====================
//
// 「搜不到」≠「仓库是空的」——纯函数判定见 warehouseInventoryEmptyState.ts,
// 与 procurement/orders/materialDropdownEmptyState.ts (#459) 同一判定顺序:
// 先看这一类批次总数(与搜索词无关), 再看有没有搜索词。

function localizedEmptyText(kind: 'materials' | 'products', totalCount: number): string {
  const result = resolveWarehouseInventoryEmpty({ totalCount, query: keywordFilter.value, kind });
  const kindLabel = tAging(`warehouse.byWarehouse.empty.kind.${kind}`);
  if (result.state === 'warehouse-empty') {
    return tAging('warehouse.byWarehouse.empty.warehouseEmpty', { kind: kindLabel });
  }
  const query = keywordFilter.value.trim();
  const total = Number(totalCount) || 0;
  return query
    ? tAging('warehouse.byWarehouse.empty.noMatchWithQuery', { kind: kindLabel, query, total })
    : tAging('warehouse.byWarehouse.empty.noMatch', { kind: kindLabel, total });
}

const materialEmptyText = computed<string>(() =>
  localizedEmptyText('materials', data.value?.materialCount ?? 0),
);

const productEmptyText = computed<string>(() =>
  localizedEmptyText('products', data.value?.productCount ?? 0),
);

// ==================== 联动 watch ====================

// 默认仓库没有任何批次时，自动换到第一个有批次的仓库（只在用户没有手动选过仓库时做一次）。
const warehousePickedByUser = ref(false);
function inventoryBatchTotal(): number {
  // 页面默认先看「原料库存」，所以以原料批次数为准；仓库只有成品批次时用户仍会看到空的原料表。
  return data.value?.materialCount ?? 0;
}
async function autoSelectWarehouseWithBatches(isCurrentFactory: () => boolean): Promise<void> {
  if (warehousePickedByUser.value || !data.value || inventoryBatchTotal() > 0) return;
  const original = selectedWarehouseId.value;
  const others = warehouseOptions.value.filter((w) => w.id !== original);
  if (others.length === 0) return;
  for (const w of others) {
    selectedWarehouseId.value = w.id;
    await loadInventory();
    if (warehousePickedByUser.value || !isCurrentFactory() || inventoryBatchTotal() > 0) return;
  }
  selectedWarehouseId.value = original;
  await loadInventory();
}

let factoryRequest = 0;
watch(selectedFactoryId, async (factoryId) => {
  const requestId = ++factoryRequest;
  const isCurrentFactory = () => requestId === factoryRequest && factoryId === selectedFactoryId.value;
  ++inventoryRequest;
  loading.value = false;
  data.value = null;
  inventoryError.value = '';
  warehouseOptions.value = [];
  selectedWarehouseId.value = '';
  if (!factoryId) return;
  warehousePickedByUser.value = false;
  await loadWarehouses(factoryId, isCurrentFactory);
  if (!isCurrentFactory() || warehousePickedByUser.value) return;
  if (selectedWarehouseId.value) {
    await loadInventory();
    if (isCurrentFactory()) await autoSelectWarehouseWithBatches(isCurrentFactory);
  }
});

function handleWarehouseChange() {
  warehousePickedByUser.value = true;
  void loadInventory();
}

function handleRefresh() {
  keywordFilter.value = '';
  loadInventory();
}

watch(ownFactoryId, async (factoryId) => {
  priceVisible.value = false;
  const visible = await readPriceVisibility();
  if (factoryId === ownFactoryId.value) priceVisible.value = visible;
}, { immediate: true });

onMounted(async () => {
  await loadFactoryNetwork();
});
</script>

<template>
  <div class="page-wrapper">
    <UCard class="filter-card">
      <template #header>
        <div class="card-header">
          <span class="page-title">{{ tAging('warehouse.byWarehouse.title') }}</span>
          <span class="hint">{{ tAging('warehouse.byWarehouse.subtitle') }}</span>
        </div>
      </template>
      <div class="filter-row">
        <div class="filter-item">
          <label>{{ tAging('warehouse.byWarehouse.factory') }}</label>
          <CompatSelect
            v-model="selectedFactoryId"
            :loading="factoryLoading"
            :placeholder="tAging('warehouse.byWarehouse.selectFactory')"
            style="width: 220px"
            filterable
          >
            <CompatOption
              v-for="opt in factoryOptions"
              :key="opt.factoryId"
              :label="opt.factoryName"
              :value="opt.factoryId"
            >
              <span style="float: left">{{ opt.factoryName }}</span>
              <span style="float: right; color: var(--cs-muted); font-size: 12px">{{ opt.factoryId }}</span>
            </CompatOption>
          </CompatSelect>
        </div>

        <div class="filter-item">
          <label>{{ tAging('warehouse.byWarehouse.warehouse') }}</label>
          <CompatSelect
            v-model="selectedWarehouseId"
            :loading="warehouseLoading"
            @change="handleWarehouseChange"
            :disabled="!selectedFactoryId"
            :placeholder="tAging('warehouse.byWarehouse.selectWarehouse')"
            style="width: 220px"
          >
            <CompatOption
              v-for="w in warehouseOptions"
              :key="w.id"
              :label="`${warehouseDisplayName(w.name, w.code)} (${w.code})`"
              :value="w.id"
            />
          </CompatSelect>
        </div>

        <div class="filter-item">
          <label>{{ tAging('warehouse.byWarehouse.search') }}</label>
          <CompatInput
            v-model="keywordFilter"
            :placeholder="tAging('warehouse.byWarehouse.searchPlaceholder')"
            prefix-icon="i-lucide-search"
            clearable
            style="width: 240px"
          />
        </div>

        <CompatButton icon="i-lucide-refresh-cw" @click="handleRefresh">{{ tAging('warehouse.byWarehouse.refresh') }}</CompatButton>
      </div>
    </UCard>

    <UCard v-if="data" class="summary-card" :ui="{ body: 'p-4 sm:px-5' }">
      <div class="summary-row">
        <div class="summary-item">
          <div class="summary-label">{{ tAging('warehouse.byWarehouse.currentSelection') }}</div>
          <div class="summary-value">
            <strong>{{ data.factoryId }}</strong>
            <span class="separator">/</span>
            <strong>{{ warehouseDisplayName(data.warehouseName, data.warehouseCode) }}</strong>
            <span class="badge">{{ data.warehouseCode }}</span>
          </div>
        </div>
        <div class="summary-item">
          <div class="summary-label">{{ tAging('warehouse.byWarehouse.materialBatches') }}</div>
          <div class="summary-value strong-blue">{{ data.materialCount }}</div>
        </div>
        <div class="summary-item">
          <div class="summary-label">{{ tAging('warehouse.byWarehouse.productBatches') }}</div>
          <div class="summary-value strong-green">{{ data.productCount }}</div>
        </div>
      </div>
    </UCard>

    <UCard class="result-card" :ui="{ body: 'flex flex-1 flex-col p-3 sm:px-4' }">
      <CompatAlert v-if="inventoryError" :title="inventoryError" type="error" :closable="false" show-icon />
      <div v-if="activeTab !== 'overview'" class="view-controls">
        <CompatRadioGroup v-model="viewMode" :aria-label="tAging('warehouse.byWarehouse.displayModeAria')">
          <CompatRadioButton value="summary">{{ tAging('warehouse.byWarehouse.modeSummary') }}</CompatRadioButton>
          <CompatRadioButton value="batches">{{ tAging('warehouse.byWarehouse.modeBatches') }}</CompatRadioButton>
        </CompatRadioGroup>
        <CompatButton v-if="activeTab === 'products' && viewMode === 'summary'" icon="i-lucide-download"
          data-testid="finished-summary-export" :disabled="!canExportFinishedSummary" :loading="exporting"
          @click="exportFinishedSummary">{{ t('warehouse.finishedSummaryExport.action') }}</CompatButton>
      </div>
      <template v-if="viewMode === 'summary' && activeTab !== 'overview' && data">
        <p class="hint">{{ tAging('warehouse.byWarehouse.summaryHint') }}</p>
        <CompatTable :data="aggregateRows" :empty-text="activeTab === 'products' ? productEmptyText : materialEmptyText" border stripe data-testid="inventory-aggregate">
          <CompatTableColumn prop="code" :label="tAging('warehouse.byWarehouse.col.code')" width="140" />
          <CompatTableColumn prop="name" :label="tAging('warehouse.byWarehouse.col.itemName')" min-width="160" />
          <CompatTableColumn prop="itemId" :label="tAging('warehouse.byWarehouse.col.itemId')" min-width="140" />
          <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.ownership')" min-width="150"><template #default="{ row }">{{ row.ownerCustomerId ? tAging('warehouse.byWarehouse.col.customerOwner', { id: row.ownerCustomerId }) : stockLabel(row.ownership) }}</template></CompatTableColumn>
          <CompatTableColumn prop="batchCount" :label="tAging('warehouse.byWarehouse.col.batchCount')" width="90" />
          <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.ledgerTotal')" width="130"><template #default="{ row }">{{ row.quantity == null ? '—' : fmtQty(row.quantity) }}</template></CompatTableColumn>
          <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.availableRemainder')" width="130"><template #default="{ row }">{{ row.available == null ? '—' : fmtQty(row.available) }}</template></CompatTableColumn>
          <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.unit')" width="80"><template #default="{ row }">{{ localizedUnit(row.unit) || '—' }}</template></CompatTableColumn>
          <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.status')" width="110"><template #default="{ row }">{{ activeTab === 'products' ? stockLabel(row.status) : getStatusText(row.status) }}
            <div v-if="activeTab === 'products'">{{ stockHelp(row.status) }}</div></template></CompatTableColumn>
          <CompatTableColumn v-if="priceVisible" :label="tAging('warehouse.byWarehouse.col.costValue')" width="140"><template #default="{ row }">{{ row.value == null ? '—' : formatAmount(row.value) }}</template></CompatTableColumn>
        </CompatTable>
      </template>
      <CompatTabs v-model="activeTab">
        <CompatTabPane name="materials">
          <template #label>
            {{ tAging('warehouse.byWarehouse.tab.materials') }}
            <span v-if="data" class="tab-count">({{ filteredMaterials.length }})</span>
          </template>

          <CompatTable
            v-if="viewMode === 'batches'"
            :data="filteredMaterials"
            :loading="loading"
            :empty-text="materialEmptyText"
            stripe
            border
            style="width: 100%"
          >
            <CompatTableColumn prop="batchNumber" :label="tAging('warehouse.byWarehouse.col.batchNumber')" width="180" show-overflow-tooltip />
            <CompatTableColumn prop="materialCode" :label="tAging('warehouse.byWarehouse.col.code')" width="150" show-overflow-tooltip>
              <template #default="{ row }">
                {{ row.materialCode || '-' }}
              </template>
            </CompatTableColumn>
            <CompatTableColumn prop="materialName" :label="tAging('warehouse.byWarehouse.col.materialName')" min-width="160" show-overflow-tooltip />
            <!-- 缺陷 A (2026-09-02): 「当前数量」拆成账面/可用两列, 各自标清口径,
                 ⛔ 不互相覆盖 —— 见脚本区 getMaterialLedgerQty / getMaterialAvailableQty 注释。 -->
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.ledgerQty')" width="110" align="right">
              <template #header>
                <CompatTooltip :content="tAging('warehouse.byWarehouse.col.ledgerQtyTip')" placement="top">
                  <span>{{ tAging('warehouse.byWarehouse.col.ledgerQty') }}</span>
                </CompatTooltip>
              </template>
              <template #default="{ row }">
                {{ getMaterialLedgerQty(row) ?? '-' }}
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.availableQty')" width="110" align="right">
              <template #header>
                <CompatTooltip :content="tAging('warehouse.byWarehouse.col.availableQtyTip')" placement="top">
                  <span>{{ tAging('warehouse.byWarehouse.col.availableQty') }}</span>
                </CompatTooltip>
              </template>
              <template #default="{ row }">
                <strong>{{ getMaterialAvailableQty(row) ?? '-' }}</strong>
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.unit')" width="80" align="center">
              <template #default="{ row }">
                {{ localizedUnit(row.quantityUnit || row.unit) || '-' }}
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.warehouse')" width="150">
              <template #default="{ row }">
                {{ warehouseDisplayName(row.warehouseName, row.warehouseCode) }}
                <span class="muted" v-if="row.warehouseCode">({{ row.warehouseCode }})</span>
              </template>
            </CompatTableColumn>
            <CompatTableColumn prop="storageLocation" :label="tAging('warehouse.byWarehouse.col.storageLocation')" width="130" show-overflow-tooltip />
            <CompatTableColumn prop="supplierName" :label="tAging('warehouse.byWarehouse.col.supplier')" width="140" show-overflow-tooltip />
            <CompatTableColumn :label="t('warehouse.materialReceiptAge')" width="120" align="right">
              <template #default="{ row }"><span data-testid="receipt-age">{{ getReceiptAge(row.receiptDate) ?? '—' }}</span></template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.expireDate')" width="120">
              <template #default="{ row }">
                <span :class="getExpireDateClass(row)">
                  {{ row.expireDate || row.expirationDate || row.expiryDate || '-' }}
                </span>
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.status')" width="100" align="center">
              <template #default="{ row }">
                <CompatTag :type="getStatusType(row.status)" size="small">{{ getStatusText(row.status) }}</CompatTag>
              </template>
            </CompatTableColumn>
          </CompatTable>
        </CompatTabPane>

        <CompatTabPane name="products">
          <template #label>
            {{ tAging('warehouse.byWarehouse.tab.products') }}
            <span v-if="data" class="tab-count">({{ filteredProducts.length }})</span>
          </template>

          <CompatTable
            v-if="viewMode === 'batches'"
            :data="filteredProducts"
            :loading="loading"
            :empty-text="productEmptyText"
            stripe
            border
            style="width: 100%"
          >
            <CompatTableColumn prop="batchNumber" :label="tAging('warehouse.byWarehouse.col.batchNumber')" width="180" show-overflow-tooltip />
            <CompatTableColumn prop="productName" :label="tAging('warehouse.byWarehouse.col.productName')" min-width="160" show-overflow-tooltip />
            <CompatTableColumn :label="tAging('warehouse.inventoryAging.warehouseDays')" width="134" align="right">
              <template #default="{ row }"><span data-testid="warehouse-age">{{ finishedGoodsAge(row.id, 'warehouseDate') }}</span></template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.inventoryAging.originalDays')" width="155" align="right">
              <template #default="{ row }"><span data-testid="original-age">{{ finishedGoodsAge(row.id, 'originalDate') }}</span></template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.producedQty')" width="110" align="right">
              <template #default="{ row }">
                {{ row.producedQuantity ?? '-' }}
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.shippedQty')" width="100" align="right">
              <template #default="{ row }">
                {{ row.shippedQuantity ?? 0 }}
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.reservedQty')" width="100" align="right">
              <template #default="{ row }">
                {{ row.reservedQuantity ?? 0 }}
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.availableQty')" width="110" align="right">
              <template #default="{ row }">
                <strong>{{ getProductAvailable(row) }}</strong>
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.unit')" width="80" align="center">
              <template #default="{ row }">
                {{ localizedUnit(row.unit) || '-' }}
              </template>
            </CompatTableColumn>
            <CompatTableColumn prop="storageLocation" :label="tAging('warehouse.byWarehouse.col.storageLocation')" width="130" show-overflow-tooltip />
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.productionDate')" width="110">
              <template #default="{ row }">
                {{ row.productionDate || '-' }}
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.expireDate')" width="120">
              <template #default="{ row }">
                <span :class="getExpireDateClass(row)">{{ row.expireDate || '-' }}</span>
              </template>
            </CompatTableColumn>
            <CompatTableColumn :label="tAging('warehouse.byWarehouse.col.status')" min-width="210">
              <template #default="{ row }">
                <CompatTag :type="getStatusType(row.status)" size="small">{{ stockLabel(row.status) }}</CompatTag>
                <div>{{ stockLabel(row.ownership) }}</div>
                <div v-if="stockHelp(row.status)">{{ stockHelp(row.status) }}</div>
                <HeldBatchLinks :rows="stockNotices.filter(b => b.batchId === row.id)" />
              </template>
            </CompatTableColumn>
          </CompatTable>
        </CompatTabPane>

        <CompatTabPane name="overview">
          <template #label>
            {{ tAging('warehouse.byWarehouse.tab.overview') }}
          </template>
          <div v-if="!data" class="empty-overview">{{ tAging('warehouse.byWarehouse.overview.empty') }}</div>
          <div v-else class="overview-grid">
            <div class="overview-block">
              <div class="overview-title">{{ tAging('warehouse.byWarehouse.overview.warehouseInfo') }}</div>
              <div class="overview-row"><span class="overview-label">{{ tAging('warehouse.byWarehouse.overview.factoryId') }}</span><span>{{ data.factoryId }}</span></div>
              <div class="overview-row"><span class="overview-label">{{ tAging('warehouse.byWarehouse.col.warehouse') }}</span><span>{{ warehouseDisplayName(data.warehouseName, data.warehouseCode) }} ({{ data.warehouseCode }})</span></div>
              <div class="overview-row" v-if="data.warehouseType"><span class="overview-label">{{ tAging('warehouse.byWarehouse.overview.type') }}</span><span>{{ data.warehouseType }}</span></div>
              <div class="overview-row"><span class="overview-label">{{ tAging('warehouse.byWarehouse.overview.warehouseUuid') }}</span><span class="muted small">{{ data.warehouseId }}</span></div>
            </div>
            <div class="overview-block">
              <div class="overview-title">{{ tAging('warehouse.byWarehouse.overview.summary') }}</div>
              <div class="overview-row"><span class="overview-label">{{ tAging('warehouse.byWarehouse.overview.materialCount') }}</span><strong class="strong-blue">{{ data.materialCount }}</strong></div>
              <div class="overview-row"><span class="overview-label">{{ tAging('warehouse.byWarehouse.overview.productCount') }}</span><strong class="strong-green">{{ data.productCount }}</strong></div>
              <div class="overview-row"><span class="overview-label">{{ tAging('warehouse.byWarehouse.overview.queryTime') }}</span><span>{{ new Date().toLocaleString() }}</span></div>
            </div>
          </div>
        </CompatTabPane>
      </CompatTabs>
    </UCard>
  </div>
</template>

<style lang="scss" scoped>
.view-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}
.page-wrapper {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.card-header {
  display: flex;
  align-items: baseline;
  gap: 12px;

  .page-title {
    font-size: 16px;
    font-weight: 600;
    color: var(--cs-text);
  }

  .hint {
    font-size: 13px;
    color: var(--cs-muted);
  }
}

.filter-row {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  align-items: center;
}

.filter-item {
  display: flex;
  gap: 8px;
  align-items: center;

  label {
    font-size: 14px;
    color: var(--cs-muted);
  }
}

.summary-row {
  display: flex;
  gap: 32px;
  align-items: center;
  flex-wrap: wrap;
}

.summary-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.summary-label {
  font-size: 12px;
  color: var(--cs-muted);
}

.summary-value {
  font-size: 18px;
  font-weight: 600;
  color: var(--cs-text);
  display: flex;
  align-items: center;
  gap: 8px;

  .separator {
    color: var(--cs-border);
  }

  .badge {
    font-size: 12px;
    background: var(--cs-primary-soft, #edf4fb);
    color: var(--cs-primary);
    padding: 2px 8px;
    border-radius: 3px;
    font-weight: normal;
  }
}

.strong-blue {
  color: var(--cs-primary);
}

.strong-green {
  color: var(--cs-success, #2e7d32);
}

.tab-count {
  color: var(--cs-muted);
  font-size: 12px;
  margin-left: 4px;
}

.muted {
  color: var(--cs-muted);
  font-size: 12px;
  margin-left: 4px;

  &.small {
    font-size: 11px;
    font-family: monospace;
  }
}

.empty-overview {
  text-align: center;
  padding: 40px;
  color: var(--cs-muted);
}

.overview-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
  padding: 8px 4px;
}

.overview-block {
  background: var(--cs-surface-subtle);
  border-radius: 4px;
  padding: 16px;
}

.overview-title {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 12px;
  color: var(--cs-text);
}

.overview-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 0;
  font-size: 14px;
  border-bottom: 1px dashed var(--cs-border);

  &:last-child {
    border-bottom: none;
  }

  .overview-label {
    color: var(--cs-muted);
  }
}

// 过期日期高亮
.expire-expired {
  color: #f56c6c;
  font-weight: 600;
}

.expire-danger {
  color: #e6a23c;
  font-weight: 500;
}

.expire-warning {
  color: var(--cs-muted);
}

.result-card {
  flex: 1;
  display: flex;
  flex-direction: column;
}
</style>
