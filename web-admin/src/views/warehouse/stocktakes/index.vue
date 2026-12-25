<script setup lang="ts">
import { useT } from '@/i18n-pilot/useT';
import { userDisplayName } from '@/utils/userDisplayName';
import { ref, reactive, computed, nextTick, onMounted, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import request, { get, post, put } from '@/api/request';
import {
  CompatAlert,
  CompatButton,
  CompatCheckbox,
  CompatCollapse,
  CompatCollapseItem,
  CompatDatePicker,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatDivider,
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatLink,
  CompatOption,
  CompatPagination,
  CompatPopover,
  CompatRadio,
  CompatRadioButton,
  CompatRadioGroup,
  CompatSelect,
  CompatTabPane,
  CompatTable,
  CompatTableColumn,
  CompatTabs,
  CompatTag,
  CompatText,
  CompatTooltip,
} from '@/components/compat';
import { useWarehouseFeedback } from '../warehouseFeedback';
import * as XLSX from 'xlsx';
import type { TableRow } from '@/types/api';
import { warehouseTypeBadge } from '@/utils/warehouse';
import { BIG_CATEGORY_OPTIONS, filterOptionsByBigCategory, type BigCategory } from '@/utils/materialCategory';
import { buildStocktakeItemUpdates } from './stocktakeItemUpdates';
// 副产抵扣只做展示格式化 —— 金额由后端 ByproductCreditService 算, 前端不重算 (见 byproductCredit.ts)
import { creditStatus, formatCredit, formatCreditUnitPrice } from './byproductCredit';
// 盲盘录入契约 —— 账面数/差异只能经这几个出口露出来, 模板里不要直接读 row.systemQty
import {
  commitRowFromServer,
  countDisplayUnit,
  countUncountedRows,
  isRowLocked,
  nextCountInputIndex,
  revealedDifference,
  revealedSystemQty,
  type StocktakeCountRow,
} from './stocktakeCount';

// Safe helpers — Vue template compiler does not support optional chaining (?.)
// in attribute bindings; delegate to these plain functions instead.
function wBadgeColor(type: unknown): string | undefined {
  return warehouseTypeBadge(String(type || ''))?.color;
}
function wBadgeLabel(type: unknown): string | undefined {
  return warehouseTypeBadge(String(type || ''))?.label;
}
function wBadgeTextColor(type: unknown): string | undefined {
  return warehouseTypeBadge(String(type || ''))?.textColor;
}

// ────────────────────────────────────────────────────────────────────────────
// Auth / permissions
// ────────────────────────────────────────────────────────────────────────────
const route = useRoute();
const router = useRouter();
const { t } = useT();
const { notify, confirmBox, promptBox } = useWarehouseFeedback();
const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('warehouse'));

// ────────────────────────────────────────────────────────────────────────────
// List state
// ────────────────────────────────────────────────────────────────────────────
const loading = ref(false);

/**
 * 结单时没回答「这批有没有不良品」的计划 —— 盘点时的补录待办。
 *
 * 为什么放在盘点页: 2026-08-26 实测生产 72 张报工单【零填写】不良品数, 而结单时
 * 「不填也能提交」。光加提示不改变任何激励 —— 零填写本身就说明下游没有任何人因为
 * 这个空值受阻。盘点是那个天然的卡点: 人本来就在数东西, 此时问「有几个坏的」是自然的。
 */
const pendingDefectCounts = ref<Array<Record<string, unknown>>>([]);
const pendingDefectLoadError = ref('');
const defectDialogVisible = ref(false);
const defectDialogRow = ref<Record<string, unknown> | null>(null);
const defectOutcome = ref<'COUNTED' | 'NONE_CONFIRMED'>('COUNTED');
const defectQuantity = ref<number | null>(null);
const defectSubmitting = ref(false);
const defectError = ref('');
async function loadPendingDefectCounts() {
  if (!factoryId.value) return;
  pendingDefectLoadError.value = '';
  try {
    const res = await get(`/${factoryId.value}/stocktakes/pending-defect-counts`);
    pendingDefectCounts.value = Array.isArray(res?.data) ? res.data : [];
  } catch (error: unknown) {
    // ⛔ 保留上次真值并持续显示错误 —— 接口挂了与确实没有待办不能长得一样。
    pendingDefectLoadError.value = error instanceof Error ? error.message : '待办加载失败，请重试。';
  }
}
function formatCompactDateTime(value: unknown): string {
  if (!value) return '—';
  const raw = String(value);
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return raw.replace('T', ' ').slice(0, 16);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
function openDefectDialog(row: Record<string, unknown>) {
  defectDialogRow.value = row;
  defectOutcome.value = 'COUNTED';
  defectQuantity.value = null;
  defectError.value = '';
  defectDialogVisible.value = true;
}
async function submitDefectCount() {
  const row = defectDialogRow.value;
  const planId = String(row?.productionPlanId || '');
  if (!planId || !factoryId.value) return;
  if (defectOutcome.value === 'COUNTED' && (!defectQuantity.value || defectQuantity.value <= 0)) {
    defectError.value = '有不良品时必须填写大于 0 的数量。';
    return;
  }
  defectSubmitting.value = true;
  defectError.value = '';
  try {
    const res = await post(`/${factoryId.value}/stocktakes/pending-defect-counts/${planId}/resolve`, {
      outcome: defectOutcome.value,
      defectQuantity: defectOutcome.value === 'COUNTED' ? defectQuantity.value : null,
    });
    notify.success(res?.message || res?.data?.message || '补录已完成');
    defectDialogVisible.value = false;
    await loadPendingDefectCounts();
  } catch (error: unknown) {
    const response = (error as { response?: { data?: { message?: string } } })?.response?.data;
    defectError.value = response?.message || (error instanceof Error ? error.message : '补录失败，请保持窗口打开并重试。');
  } finally {
    defectSubmitting.value = false;
  }
}
const tableData = ref<TableRow[]>([]);
const pagination = ref({ page: 1, size: 20, total: 0 });
const statusFilter = ref('');

// Status display mapping
const statusMap: Record<string, { label: string; type: string }> = {
  INITIATED: { label: '已发起', type: 'info' },
  COUNTING: { label: '盘点中', type: 'warning' },
  CANCELLED: { label: '已取消', type: 'info' },
  PENDING_APPROVAL: { label: '待审批', type: 'warning' },
  APPROVED: { label: '已审批', type: 'success' },
  APPLIED: { label: '已应用', type: 'success' },
  REJECTED: { label: '已驳回', type: 'danger' },
  RECOUNT_REQUIRED: { label: '需重新盘点', type: 'warning' },
};

// ────────────────────────────────────────────────────────────────────────────
// Warehouses for dropdown
// ────────────────────────────────────────────────────────────────────────────
const warehouses = ref<TableRow[]>([]);

async function loadWarehouses() {
  if (!factoryId.value) return;
  try {
    const res = await get(`/${factoryId.value}/factory/warehouses`);
    if (res.success && Array.isArray(res.data)) warehouses.value = res.data;
  } catch { /* silent */ }
}

function warehouseName(id: string) {
  const w = warehouses.value.find((x) => String(x.id) === String(id));
  return w ? String(w.name || id) : id;
}

const currentUserId = computed(() => String(authStore.user?.id ?? ''));

function canCancelStocktake(row: TableRow | null | undefined): boolean {
  if (!row || !canWrite.value) return false;
  const status = String(row.status || '');
  const actorId = currentUserId.value.trim();
  const initiatedBy = String(row.initiatedBy ?? '').trim();
  return actorId !== '' && initiatedBy !== ''
    && (status === 'INITIATED' || status === 'COUNTING')
    && initiatedBy === actorId;
}

// ────────────────────────────────────────────────────────────────────────────
// Load list
// ────────────────────────────────────────────────────────────────────────────
async function loadData() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const params: Record<string, unknown> = {
      page: Math.max(0, pagination.value.page - 1), // CompatPagination is 1-based; backend expects 0-based
      size: pagination.value.size,
    };
    if (statusFilter.value) params.status = statusFilter.value;
    const res = await get(`/${factoryId.value}/stocktakes`, { params });
    if (res.success && res.data) {
      const d = res.data;
      tableData.value = d.content || d || [];
      pagination.value.total = d.totalElements ?? tableData.value.length;
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '加载失败'), duration: 0, showClose: true });
  } finally {
    loading.value = false;
  }
}

function handlePageChange(page: number) {
  pagination.value.page = page;
  loadData();
}

function handleFilterChange() {
  pagination.value.page = 1;
  loadData();
}

function openRecountDetail(id: unknown) {
  if (id) openDetail({ id: String(id) } as TableRow);
}

// ────────────────────────────────────────────────────────────────────────────
// Monthly prompt: check if this month already has a task
// ────────────────────────────────────────────────────────────────────────────
const currentMonth = computed(() => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
});

const hasThisMonthTask = computed(() => {
  return tableData.value.some((row) => String(row.periodMonth || '').startsWith(currentMonth.value));
});

// ────────────────────────────────────────────────────────────────────────────
// Initiate dialog
// ────────────────────────────────────────────────────────────────────────────
const initiateDialogVisible = ref(false);
const initiateLoading = ref(false);
const initiateForm = reactive({
  warehouseId: '',
  inventoryScope: 'RAW_MATERIAL' as 'RAW_MATERIAL' | 'FINISHED_GOODS',
  notes: '',
  reconciliationPreset: 'LAST_APPLIED',
  reconciliationRange: [] as string[],
  // 临时/专项盘点 (fool-proof Rule 5: 月底约束不再是 dead-end — 月底前也有出口)
  adHoc: false,
  adHocReasonSelect: '',
  adHocReasonOther: '',
});

// fool-proof Rule 3: 自由文本改约束下拉 (标准原因 + 其他才显文本框)
const adHocReasonOptions = [
  { value: 'THEFT_SUSPECTED', label: '疑似失窃' },
  { value: 'DAMAGE', label: '货物损坏' },
  { value: 'CUSTOMER_AUDIT', label: '客户抽查' },
  { value: 'SPECIAL_REVIEW', label: '专项复核' },
  { value: 'OTHER', label: '其他' },
];

function resolveAdHocReason(): string {
  if (!initiateForm.adHoc) return '';
  if (initiateForm.adHocReasonSelect === 'OTHER') return initiateForm.adHocReasonOther.trim();
  return adHocReasonOptions.find((o) => o.value === initiateForm.adHocReasonSelect)?.label || '';
}

const adHocReasonValid = computed(() => initiateForm.adHoc && !!resolveAdHocReason());

// ────────────────────────────────────────────────────────────────────────────
// 月底约束展示态 (fool-proof Rule 1: 边界必须在填表前展示, 不能填完点提交才报错)
// ────────────────────────────────────────────────────────────────────────────
interface InitiateConstraint {
  monthEndThreshold: number;
  canInitiateToday: boolean;
  today: string;
  nextAllowedDate: string;
  serverNow?: string;
  periodMonth?: string;
}
const initiateConstraint = ref<InitiateConstraint | null>(null);
const initiateConstraintLoading = ref(false);

async function loadInitiateConstraint() {
  if (!factoryId.value) return;
  initiateConstraintLoading.value = true;
  try {
    const res = await get(`/${factoryId.value}/stocktakes/initiate-constraint`);
    if (res.success && res.data) {
      initiateConstraint.value = res.data;
      const serverNow = String(res.data.serverNow || '');
      if (serverNow) {
        const monthStart = `${serverNow.slice(0, 7)}-01T00:00:00`;
        initiateForm.reconciliationRange = [monthStart, serverNow];
      }
    }
  } catch { /* 展示态加载失败不阻塞发起 — 后端 initiate() 仍会真实校验并报错 */ }
  finally { initiateConstraintLoading.value = false; }
}

const reconciliationPresetOptions = [
  { value: 'LAST_APPLIED', label: '自上次已应用盘点以来（默认）' },
  { value: 'LAST_7_DAYS', label: '过去7天' },
  { value: 'MONTH', label: '本月' },
  { value: 'QUARTER', label: '本季度' },
  { value: 'YEAR', label: '过去1年' },
  { value: 'CUSTOM', label: '自定义开始时间' },
];

function onReconciliationRangeChange(value: string[] | null) {
  if (!value?.[0]) return;
  const lockedEnd = String(initiateConstraint.value?.serverNow || value[1] || '');
  initiateForm.reconciliationRange = [value[0], lockedEnd];
}

function formatBusinessDateTime(value: unknown): string {
  if (!value) return '—';
  const date = new Date(String(value));
  if (Number.isNaN(date.getTime())) return String(value).replace('T', ' ').slice(0, 19);
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit', weekday: 'short',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  }).format(date);
}

function formatGroupedQuantity(value: unknown): string {
  if (!value || typeof value !== 'object') return '0';
  const entries = Object.entries(value as Record<string, number>);
  if (!entries.length) return '0';
  return entries.map(([unit, qty]) => `${qty}${countDisplayUnit(unit)}`).join('、');
}

function approvalEvidence(row: TableRow | null): TableRow {
  return (row?.approvalEvidence as TableRow) || {};
}

function openInitiateDialog() {
  initiateForm.warehouseId = '';
  initiateForm.inventoryScope = 'RAW_MATERIAL';
  initiateForm.notes = '';
  initiateForm.reconciliationPreset = 'LAST_APPLIED';
  initiateForm.reconciliationRange = [];
  initiateForm.adHoc = false;
  initiateForm.adHocReasonSelect = '';
  initiateForm.adHocReasonOther = '';
  initiateDialogVisible.value = true;
  void loadInitiateConstraint();
}

async function submitInitiate() {
  if (!initiateForm.warehouseId) {
    notify.warning({ message: '请选择仓库', duration: 3000 });
    return;
  }
  // 防呆 Rule 1 + Rule 5: 月底约束已在弹窗打开时展示, 此处兜底拦截 (防用户在约束加载完成前抢点提交)。
  // Rule 5 (无 dead-end): 常规盘点被约束挡住时, 提供【临时/专项盘点】出口 — 勾选 + 填写标准原因即可绕过。
  if (initiateConstraint.value && !initiateConstraint.value.canInitiateToday && !adHocReasonValid.value) {
    notify.warning({
      message: initiateForm.adHoc
        ? '请选择临时盘点原因（或填写补充说明）后再发起'
        : `本月盘点只能在每月${initiateConstraint.value.monthEndThreshold}日后发起，下次可发起日期: ${initiateConstraint.value.nextAllowedDate}；如需临时/专项清点（疑似失窃/货物损坏等），勾选下方【临时盘点】并填写原因。`,
      duration: 0, showClose: true,
    });
    return;
  }
  initiateLoading.value = true;
  try {
    const adHocReason = resolveAdHocReason();
    const res = await post(`/${factoryId.value}/stocktakes`, {
      warehouseId: initiateForm.warehouseId,
      inventoryScope: initiateForm.inventoryScope,
      notes: initiateForm.notes,
      reconciliationPreset: initiateForm.reconciliationPreset,
      reconciliationStartAt: initiateForm.reconciliationPreset === 'CUSTOM'
        ? initiateForm.reconciliationRange[0]
        : null,
      adHoc: initiateForm.adHoc,
      adHocReason,
    });
    if (res.success) {
      notify.success({ message: '盘点任务已发起', duration: 3000 });
      initiateDialogVisible.value = false;
      await loadData();
      const created = res.data as TableRow | undefined;
      if (created?.id) {
        const opened = await openCountDialog(created);
        if (!opened) {
          notify.warning({
            message: `盘点单 ${created.stocktakeNo || created.id} 已创建，但自动打开录入失败；请从列表点击“录入”继续。`,
            duration: 0, showClose: true,
          });
        }
      }
    } else {
      notify.error({ message: res.message || '发起失败', duration: 0, showClose: true });
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '发起失败'), duration: 0, showClose: true });
  } finally {
    initiateLoading.value = false;
  }
}

// ────────────────────────────────────────────────────────────────────────────
// Bulk import dialog (导出模板 → 填实盘 → 导入比对 → 确认校正)
// ────────────────────────────────────────────────────────────────────────────
interface BulkMatchedLine {
  materialBatchId: string | null; batchNumber: string; materialName: string; unit: string;
  systemQty: number | null; actualQty: number | null; differenceQty: number | null; differenceType: string | null;
  materialTypeId?: string | null; unitPrice?: number | null; willCreate?: boolean;
}
interface BulkRowError { rowNumber: number; batchNumber: string; materialName: string; reason: string; }

// 盘点差异预览 — 镜像后端 StocktakeDiffPreviewDTO (backend/.../dto/factory/StocktakeDiffPreviewDTO.java)
interface DiffPreviewLine {
  itemId: string;
  materialBatchId: string | null;
  batchNumber: string | null;
  materialName: string | null;
  systemQty: number | null;
  actualQty: number | null;
  differenceQty: number | null;
  differenceType: string | null;
}
interface DiffPreviewResponse {
  stocktakeId?: string;
  stocktakeNo?: string;
  periodMonth?: string;
  diffLines: DiffPreviewLine[];
  surplusCount: number;
  shortageCount: number;
  matchCount: number;
}
interface BulkPreview {
  stocktakeId?: string | null; stocktakeNo?: string | null;
  warehouseId: string; warehouseName: string; periodMonth?: string;
  totalRows: number; matchedCount: number; surplusCount: number; shortageCount: number;
  matchCount: number; skippedCount: number; willCreateCount?: number; errorCount: number;
  matchedLines: BulkMatchedLine[]; errors: BulkRowError[];
}

const bulkDialogVisible = ref(false);
const bulkLoading = ref(false);
const bulkFile = ref<File | null>(null);
const bulkFileInputOpening = ref<HTMLInputElement | null>(null);
const bulkFileInputRegular = ref<HTMLInputElement | null>(null);
const bulkPreview = ref<BulkPreview | null>(null);
const bulkForm = reactive({
  warehouseId: '',
  periodMonth: currentMonth.value,
  openingMode: false,
});

function openBulkDialog() {
  bulkForm.warehouseId = '';
  bulkForm.periodMonth = currentMonth.value;
  bulkForm.openingMode = false;
  bulkFile.value = null;
  bulkPreview.value = null;
  openingEntryMode.value = 'ROWS';
  resetOpeningRows();
  bulkDialogVisible.value = true;
}

// 期初建账勾选框可以在两个入口摸到（顶层「期初建账/期初入库」按钮 或 「批量导入盘点」弹窗里勾选），
// 两处都要能用「逐条录入」— 用户勾上时才去按需加载物料下拉数据（避免每次开弹窗都请求一次）。
function onOpeningModeChange(checked: boolean) {
  bulkPreview.value = null;
  if (checked && materialOptions.value.length === 0) {
    void loadMaterialOptions();
  }
}

// fool-proof Rule 5 (无 dead-end): 期初建账此前只能靠"批量导入盘点"弹窗里一个不起眼的
// 勾选框才能摸到 (bulkForm.openingMode) — 新仓管员根本发现不了入口。加一个独立的、
// 有清楚文字的顶层按钮, 直接复用现成的批量导入 dialog + 预置勾选, 不重新实现导入流程。
const bulkDialogTitle = computed(() =>
  bulkForm.openingMode
    ? '期初建账 / 期初入库（新增期初物料 + 校正已有批次）'
    : '批量导入盘点（导出模板 → 填实盘 → 导入比对 → 确认校正）'
);

function openOpeningEntry() {
  openBulkDialog();
  bulkForm.openingMode = true;
  openingEntryMode.value = 'ROWS';
  resetOpeningRows();
  if (materialOptions.value.length === 0) void loadMaterialOptions();
}

// ────────────────────────────────────────────────────────────────────────────
// 期初建账 — 逐条录入 (IN-APP row-by-row entry, 不需要 Excel)
//
// 客户反馈: 仓管/工厂主文化素质参差不齐, Excel 导出→填→再导入 对他们太难。加一个"添加一行"式
// 的表格录入 —— 选物料 + 填数量(+单价可选), 逐条加。提交时不新建后端逻辑, 而是在浏览器内生成
// 一份跟"导出模板"列结构完全一致的虚拟 Excel (复用 xlsx 库; 写法当初参考的 production/bom/index.vue
// 已于 2026-08-07 阶段 5 删除, 此处不依赖它)，再喂给已经跑通的 doBulkPreview / doBulkConfirm（跟用户手填 Excel 上传走的是同一段
// 后端代码：建壳 create-if-missing → initiate 快照 → apply 盘盈 → 借1403/贷4001 凭证）。
// 这样零后端改动、零新流程分叉 —— 只是把"怎么产生这份 Excel"从"用户自己在 Excel 里操作"
// 换成"页面表格帮用户生成"。
// ────────────────────────────────────────────────────────────────────────────
type OpeningEntryMode = 'ROWS' | 'EXCEL';
const openingEntryMode = ref<OpeningEntryMode>('ROWS');

interface OpeningMaterialOption {
  id: string;
  name: string;
  code: string;
  unit: string;
  category?: string;
}
const materialOptions = ref<OpeningMaterialOption[]>([]);
const materialOptionsLoading = ref(false);

async function loadMaterialOptions() {
  if (!factoryId.value) return;
  materialOptionsLoading.value = true;
  try {
    const res = await get<OpeningMaterialOption[] | { content: OpeningMaterialOption[] }>(
      `/${factoryId.value}/raw-material-types/active`
    );
    if (res.success && res.data) {
      const data = res.data;
      materialOptions.value = Array.isArray(data) ? data : (data.content || []);
    }
  } catch {
    // 静默失败: 逐条录入下拉物料为空时, 用户仍可切到「Excel 批量导入」tab
  } finally {
    materialOptionsLoading.value = false;
  }
}

interface OpeningRow {
  materialTypeId: string;
  materialName: string;
  quantity: number | null;
  unitPrice: number | null;
  unit: string;
  _bigCategory: BigCategory | '';
}

function newOpeningRow(): OpeningRow {
  return { materialTypeId: '', materialName: '', quantity: null, unitPrice: null, unit: 'kg', _bigCategory: '原料' };
}

const openingRows = ref<OpeningRow[]>([newOpeningRow()]);

function resetOpeningRows() {
  openingRows.value = [newOpeningRow()];
}

function addOpeningRow() {
  openingRows.value.push(newOpeningRow());
}

function removeOpeningRow(idx: number) {
  openingRows.value.splice(idx, 1);
  if (openingRows.value.length === 0) addOpeningRow(); // 防呆: 表格至少留一行, 不留空白死状态
}

function materialsForOpeningRow(row: OpeningRow): OpeningMaterialOption[] {
  return filterOptionsByBigCategory(materialOptions.value, row._bigCategory);
}

function handleOpeningMaterialChange(idx: number, materialId: string) {
  const row = openingRows.value[idx];
  const m = materialOptions.value.find((o) => o.id === materialId);
  if (row && m) {
    row.materialName = m.name;
    if (m.unit) row.unit = m.unit;
  }
}

// fool-proof Rule 1: 提交前先在页面上校验清楚, 不要点了「提交」才报"服务器错误"
function validateOpeningRows(): string | null {
  if (!bulkForm.warehouseId) return '请先选择仓库';
  if (!bulkForm.periodMonth) return '请填写月份';
  const filled = openingRows.value.filter((r) => r.materialTypeId && r.quantity != null && Number(r.quantity) > 0);
  if (filled.length === 0) return '请至少填写一行：选择物料 + 填写数量（大于 0）';
  return null;
}

// 把逐条录入的行, 在浏览器里打包成一份跟「下载模板」列结构完全一致的虚拟 Excel 文件,
// 复用既有的 doBulkPreview / doBulkConfirm（同一段后端代码, 见上方大注释）。
// 列顺序必须跟 StocktakeImportRowDTO 的 @ExcelProperty index 完全对应（后端按位置读, 不按表头文字）：
// 0 物料名称 / 1 批次号*(留空=新物料) / 2 仓库 / 3 账面数量(忽略) / 4 单位 / 5 实盘数量 / 6 单价(可空)
function buildOpeningRowsFile(): File | null {
  const err = validateOpeningRows();
  if (err) {
    notify.warning({ message: err, duration: 3000 });
    return null;
  }
  const wname = warehouseName(bulkForm.warehouseId);
  const header = ['物料名称', '批次号*', '仓库', '账面数量', '单位', '实盘数量', '单价(期初建账新建填写,可空)'];
  const dataRows = openingRows.value
    .filter((r) => r.materialTypeId && r.quantity != null && Number(r.quantity) > 0)
    .map((r) => [
      r.materialName,
      '', // 批次号留空 → 后端按"新物料"从 0 盘盈建账
      wname,
      '',
      r.unit || 'kg',
      Number(r.quantity),
      r.unitPrice != null ? Number(r.unitPrice) : '',
    ]);
  const ws = XLSX.utils.aoa_to_sheet([header, ...dataRows]);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, '库存盘点');
  const wbout = XLSX.write(wb, { bookType: 'xlsx', type: 'array' });
  return new File([wbout], `期初建账-逐条录入-${bulkForm.periodMonth}.xlsx`, {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  });
}

async function doOpeningRowsPreview() {
  const file = buildOpeningRowsFile();
  if (!file) return;
  bulkFile.value = file;
  await doBulkPreview();
}

async function doOpeningRowsConfirm() {
  const file = buildOpeningRowsFile();
  if (!file) return;
  bulkFile.value = file;
  await doBulkConfirm();
}

// 弹窗底部「预览比对」/「确认导入」按钮统一入口 — 期初建账+逐条录入 时走行数据打包,
// 其余情况(常规批量导入 / 期初建账+Excel tab) 走既有的 Excel 上传路径。
const isOpeningRowsMode = computed(() => bulkForm.openingMode && openingEntryMode.value === 'ROWS');

// A preview is a snapshot of the selected warehouse, period and source rows.
// Any input change requires the operator to review the new snapshot before import.
watch(
  [
    () => bulkForm.warehouseId,
    () => bulkForm.periodMonth,
    () => bulkForm.openingMode,
    openingEntryMode,
    openingRows,
  ],
  () => { bulkPreview.value = null; },
  { deep: true },
);

const bulkConfirmDisabledReason = computed(() => {
  if (bulkLoading.value) return '正在处理，请稍候';
  if (!bulkPreview.value) return '请先预览比对，确认导入前需核对本次数据';
  if (bulkPreview.value.matchedCount === 0) return '预览中没有可导入的匹配数据，请修正后重新预览比对';
  return '';
});

async function runBulkPreview() {
  if (isOpeningRowsMode.value) await doOpeningRowsPreview();
  else await doBulkPreview();
}

async function runBulkConfirm() {
  if (isOpeningRowsMode.value) await doOpeningRowsConfirm();
  else await doBulkConfirm();
}

// 下载当前库存填报模板（blob）
async function downloadBulkTemplate() {
  if (!bulkForm.warehouseId) {
    notify.warning({ message: '请先选择仓库', duration: 3000 });
    return;
  }
  try {
    // _keepResponse: true 必须 — 否则响应拦截器把 blob 解成 {success,data,message} 信封,
    // new Blob([信封对象]) 会 String() 成 "[object Object]" → 下载出损坏文件 (2026-07-03 修).
    const resp = await request.get<Blob>(`/${factoryId.value}/stocktakes/bulk-import/template`, {
      params: { warehouseId: bulkForm.warehouseId },
      responseType: 'blob',
      _keepResponse: true,
    });
    const blob = new Blob([resp.data as unknown as BlobPart], {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const wname = warehouseName(bulkForm.warehouseId);
    a.download = `库存盘点模板-${wname}-${bulkForm.periodMonth}.xlsx`;
    a.click();
    URL.revokeObjectURL(url);
  } catch (e) {
    notify.error({ message: `模板下载失败：${String((e as Error).message || '')}`, duration: 0, showClose: true });
  }
}

// manual file input: 记录选中文件，不自动上传
function onBulkInputChange(event: Event) {
  const input = event.target as HTMLInputElement;
  bulkFile.value = input.files?.[0] || null;
  bulkPreview.value = null; // 换文件后清空旧预览
  input.value = '';
}

function buildBulkFormData(): FormData | null {
  if (!bulkForm.warehouseId) {
    notify.warning({ message: '请选择仓库', duration: 3000 });
    return null;
  }
  if (!bulkFile.value) {
    notify.warning({ message: '请选择填好的 Excel 文件', duration: 3000 });
    return null;
  }
  const fd = new FormData();
  fd.append('file', bulkFile.value);
  return fd;
}

// 预览：read-only 比对
async function doBulkPreview() {
  const fd = buildBulkFormData();
  if (!fd) return;
  bulkLoading.value = true;
  try {
    const previewParams = new URLSearchParams({
      warehouseId: bulkForm.warehouseId,
      openingMode: String(bulkForm.openingMode),
    });
    const res = await post(
      `/${factoryId.value}/stocktakes/bulk-import/preview?${previewParams.toString()}`,
      fd,
    );
    if (res.success) {
      bulkPreview.value = res.data as unknown as BulkPreview;
    } else {
      notify.error({ message: res.message || '比对失败', duration: 0, showClose: true });
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '比对失败'), duration: 0, showClose: true });
  } finally {
    bulkLoading.value = false;
  }
}

// 确认：创建盘点 + 回填实盘
async function doBulkConfirm() {
  const fd = buildBulkFormData();
  if (!fd) return;
  if (!bulkForm.periodMonth) {
    notify.warning({ message: '请选择盘点月份', duration: 3000 });
    return;
  }
  const okText = bulkForm.openingMode
    ? '确认将按【期初建账】创建盘点（生效后过账期初权益凭证，不计营业外收入）'
    : '确认创建盘点任务并回填实盘数量？';
  try {
    await confirmBox(okText, '确认导入', { type: 'warning' });
  } catch { return; }
  bulkLoading.value = true;
  try {
    const params = new URLSearchParams({
      warehouseId: bulkForm.warehouseId,
      periodMonth: bulkForm.periodMonth,
      openingMode: String(bulkForm.openingMode),
    });
    const res = await post(`/${factoryId.value}/stocktakes/bulk-import/confirm?${params.toString()}`, fd);
    if (res.success) {
      notify.success({ message: res.message || '盘点任务已创建', duration: 5000, showClose: true });
      bulkDialogVisible.value = false;
      loadData();
    } else {
      notify.error({ message: res.message || '导入失败', duration: 0, showClose: true });
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '导入失败'), duration: 0, showClose: true });
  } finally {
    bulkLoading.value = false;
  }
}

function diffTypeTag(t: string | null): string {
  if (t === 'SURPLUS') return 'success';
  if (t === 'SHORTAGE') return 'danger';
  if (t === 'MATCH') return 'info';
  return '';
}
function diffTypeLabel(t: string | null): string {
  if (t === 'SURPLUS') return '盘盈';
  if (t === 'SHORTAGE') return '盘亏';
  if (t === 'MATCH') return '账实一致';
  return '未盘点';
}

// ────────────────────────────────────────────────────────────────────────────
// Detail / counting dialog
// ────────────────────────────────────────────────────────────────────────────
const detailDialogVisible = ref(false);
const detailData = ref<TableRow | null>(null);
const detailLoading = ref(false);
const diffPreview = ref<DiffPreviewLine[]>([]);
const diffLoading = ref(false);
const diffLoadError = ref('');

async function openDetail(row: TableRow) {
  detailData.value = row;
  detailDialogVisible.value = true;
  diffPreview.value = [];
  diffLoadError.value = '';
  detailLoading.value = true;
  try {
    const res = await get(`/${factoryId.value}/stocktakes/${row.id}`);
    if (res.success && res.data) detailData.value = res.data;
    const status = String(detailData.value?.status || row.status || '');
    if (status === 'APPROVED' || status === 'APPLIED' || status === 'RECOUNT_REQUIRED') {
      await loadDiffPreview(String(row.id));
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '盘点详情加载失败'), duration: 0, showClose: true });
  } finally {
    detailLoading.value = false;
  }
}

function correctionValue(value: unknown): string {
  return value === null || value === undefined || value === '' ? '—' : String(value);
}

function correctionStatusLabel(status: unknown): string {
  if (status === 'APPROVED_APPLIED') return '已审批并生效';
  if (status === 'PENDING_APPROVAL') return '待审批';
  if (status === 'REJECTED') return '已驳回';
  return String(status || '—');
}

async function loadDiffPreview(stocktakeId: string) {
  diffLoading.value = true;
  diffLoadError.value = '';
  try {
    // ⚠️ Bug fix (2026-07): 后端 DTO 字段是 `diffLines`（StocktakeDiffPreviewDTO.diffLines）,
    // 之前误读 `res.data.items`（不存在的字段）→ 差异预览表格一直渲染"暂无数据"。
    const res = await get<DiffPreviewResponse>(`/${factoryId.value}/stocktakes/${stocktakeId}/diff-preview`);
    if (!res.success || !res.data || !Array.isArray(res.data.diffLines)) {
      throw new Error(res.message || '差异预览加载失败');
    }
    diffPreview.value = res.data.diffLines;
  } catch (e) {
    diffPreview.value = [];
    diffLoadError.value = String((e as Error).message || '差异预览加载失败');
  } finally {
    diffLoading.value = false;
  }
}

// ────────────────────────────────────────────────────────────────────────────
// Count entry dialog (录入实际数量)
// ────────────────────────────────────────────────────────────────────────────
const countDialogVisible = ref(false);
const countLoading = ref(false);
const countItems = ref<StocktakeCountRow[]>([]);
const countStocktakeId = ref('');
const countStocktakeNo = ref('');
const countIsFinishedGoods = ref(false);
const countUncounted = computed(() => countUncountedRows(countItems.value));

// ── 副产价值确认 ──────────────────────────────────────────────────────────
// 副产批次在盘点时确认单价, 抵扣额 = 盘点重量 × 确认单价 (Steve 2026-07-31: 盘点以实物为准)。
// 🔴 金额一律取后端返回值, 这里不做任何乘法 —— 前端再算一遍就是本仓第六处「同一件事多套实现」。
interface ByproductCreditRow {
  batchId: string;
  batchNumber: string;
  materialName: string | null;
  unit: string;
  reportedQuantity: number | null;
  stocktakeQuantity: number | null;
  differenceQuantity: number | null;
  unitPrice: number | null;
  priceConfirmedAt: string | null;
  credit: number | null;
  creditStatus: string;
  /** 输入框的待确认值, 不参与展示计算 */
  draftUnitPrice: number | null;
}
const byproductCredits = ref<ByproductCreditRow[]>([]);
const byproductLoading = ref(false);

async function loadByproductCredits(stocktakeId: string) {
  byproductLoading.value = true;
  try {
    const res = await get(`/${factoryId.value}/stocktakes/${stocktakeId}/byproduct-credits`);
    byproductCredits.value = ((res.success && res.data) || []).map((row: TableRow) => ({
      batchId: String(row.batchId || ''),
      batchNumber: String(row.batchNumber || row.batchId || ''),
      materialName: row.materialName == null ? null : String(row.materialName),
      unit: String(row.unit || ''),
      reportedQuantity: row.reportedQuantity == null ? null : Number(row.reportedQuantity),
      stocktakeQuantity: row.stocktakeQuantity == null ? null : Number(row.stocktakeQuantity),
      differenceQuantity: row.differenceQuantity == null ? null : Number(row.differenceQuantity),
      unitPrice: row.unitPrice == null ? null : Number(row.unitPrice),
      priceConfirmedAt: row.priceConfirmedAt == null ? null : String(row.priceConfirmedAt),
      credit: row.credit == null ? null : Number(row.credit),
      creditStatus: String(row.creditStatus || 'PENDING'),
      // 预填已确认的单价; 未确认时留空, 不拿 0 占位 (0 是「确认不值钱」这个真实结论)
      draftUnitPrice: row.unitPrice == null ? null : Number(row.unitPrice),
    }));
  } catch (e) {
    notify.error({ message: String((e as Error).message || '副产批次加载失败'), duration: 0, showClose: true });
  } finally {
    byproductLoading.value = false;
  }
}

async function confirmByproductPrice(row: ByproductCreditRow) {
  if (row.draftUnitPrice == null) {
    notify.warning('请先填写单价；确认为 0 请显式填 0');
    return;
  }
  byproductLoading.value = true;
  try {
    const res = await post(
      `/${factoryId.value}/stocktakes/${countStocktakeId.value}/byproduct-credits/${row.batchId}/confirm-price`,
      { unitPrice: row.draftUnitPrice },
    );
    if (res.success) {
      notify.success('副产单价已确认');
      await loadByproductCredits(countStocktakeId.value);
    } else {
      // 原样展示后端 message, sticky
      notify.error({ message: res.message || '确认失败', duration: 0, showClose: true });
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '确认失败'), duration: 0, showClose: true });
  } finally {
    byproductLoading.value = false;
  }
}

async function openCountDialog(row: TableRow): Promise<boolean> {
  countStocktakeId.value = String(row.id);
  countStocktakeNo.value = String(row.stocktakeNo || row.id);
  countIsFinishedGoods.value = row.inventoryScope === 'FINISHED_GOODS';
  countLoading.value = true;
  countDialogVisible.value = true;
  byproductCredits.value = [];
  void loadByproductCredits(String(row.id));
  try {
    const res = await get(`/${factoryId.value}/stocktakes/${row.id}`);
    if (res.success && res.data) {
      countIsFinishedGoods.value = (res.data.inventoryScope || row.inventoryScope) === 'FINISHED_GOODS';
      const items = res.data.items || [];
      countItems.value = items.map((item: TableRow) => ({
        id: String(item.id),
        batchId: String(item.finishedGoodsBatchId || item.materialBatchId || ''),
        batchNo: String(item.batchNumber || item.finishedGoodsBatchId || item.materialBatchId || ''),
        materialCode: String(item.materialCode || item.productTypeId || item.rawMaterialTypeId || ''),
        materialName: String(item.materialName || item.materialCode || item.productTypeId || item.rawMaterialTypeId || ''),
        unit: String(item.quantityUnit || ''),
        systemQty: Number(item.systemQty ?? 0),
        actualQty: item.actualQty != null ? Number(item.actualQty) : null,
        notes: String(item.notes || ''),
        // 服务端已有实盘数 = 这行上一轮就提交过 ⇒ 已锁定, 账面/差异可见
        committed: item.actualQty != null,
        differenceQty: item.differenceQty != null ? Number(item.differenceQty) : null,
        differenceType: item.differenceType != null ? String(item.differenceType) : null,
      }));
      return true;
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '加载失败'), duration: 0, showClose: true });
  } finally {
    countLoading.value = false;
  }
  return false;
}

// ⛔ 这里曾有「全部按账面数量填入」/「覆盖全部为账实一致」/ 每行「账实一致」三个
//    快捷填充。它们比"显示账面数"更彻底 —— 一键就能把整张盘点表变成系统数的副本,
//    盘点本身归零。盲盘下不能存在这种入口, 已整体删除, 不要再加回来。
//    (守它的断言在 __tests__/stocktakeCount.spec.ts)

async function focusNextCountInput(index: number) {
  const nextIndex = nextCountInputIndex(index, countItems.value.length);
  if (nextIndex == null) return;
  await nextTick();
  document.querySelector<HTMLInputElement>(`[data-count-index="${nextIndex}"] input`)?.focus();
}

function handleCountTab(event: KeyboardEvent, index: number) {
  if (nextCountInputIndex(index, countItems.value.length) == null) return;
  event.preventDefault();
  void focusNextCountInput(index);
}

/** 本次会话里已提交过至少一行 —— 决定关闭对话框时要不要刷新列表 */
const countCommittedAny = ref(false);
/** 正在提交的行 id, 用来只转这一行的 loading */
const countSubmittingRowId = ref('');

/**
 * 盲盘: **逐行提交**。提交 = 落库 + 锁定 + 揭示账面/差异, 三件事同时发生。
 *
 * ⛔ 不做批量「保存暂存」—— 一次提交多行就等于让人先把整张表填完再一起看差异,
 *    而中途任何一行的差异都会污染后面几行的判断。逐行提交才保住行与行之间的独立性。
 */
async function submitCountRow(row: StocktakeCountRow) {
  if (isRowLocked(row)) return;
  if (row.actualQty == null) {
    notify.warning({ message: '请先填写本行实盘数量再提交', duration: 3000 });
    return;
  }
  countSubmittingRowId.value = row.id;
  try {
    const updates = buildStocktakeItemUpdates([row]);
    const res = await put(`/${factoryId.value}/stocktakes/${countStocktakeId.value}/items`, updates);
    if (!res.success) {
      notify.error({ message: res.message || '提交失败', duration: 0, showClose: true });
      return;
    }
    // 差异一律回读服务端算的那一份 (FactoryStocktakeItem.differenceQty)。
    // ⛔ 不在前端做 actualQty - systemQty —— 那是本仓「同一件事两套实现」的老毛病。
    const detail = await get(`/${factoryId.value}/stocktakes/${countStocktakeId.value}`);
    const serverItem = ((detail.success && detail.data?.items) || [])
      .find((it: TableRow) => String(it.id) === row.id);
    if (!serverItem) {
      notify.warning({
        message: '已提交，但没能读回服务端算的差异；请关闭后重新打开录入核对。',
        duration: 0, showClose: true,
      });
      return;
    }
    const index = countItems.value.findIndex((it) => it.id === row.id);
    if (index >= 0) {
      countItems.value[index] = commitRowFromServer(countItems.value[index], {
        actualQty: serverItem.actualQty != null ? Number(serverItem.actualQty) : null,
        differenceQty: serverItem.differenceQty != null ? Number(serverItem.differenceQty) : null,
        differenceType: serverItem.differenceType != null ? String(serverItem.differenceType) : null,
      });
    }
    countCommittedAny.value = true;
  } catch (e) {
    notify.error({ message: String((e as Error).message || '提交失败'), duration: 0, showClose: true });
  } finally {
    countSubmittingRowId.value = '';
  }
}

function closeCountDialog() {
  countDialogVisible.value = false;
  if (countCommittedAny.value) {
    countCommittedAny.value = false;
    loadData();
  }
}

// ────────────────────────────────────────────────────────────────────────────
// Submit for approval
// ────────────────────────────────────────────────────────────────────────────
const submitLoading = ref(false);

async function submitForApproval(row: TableRow) {
  const detailRes = await get(`/${factoryId.value}/stocktakes/${row.id}`);
  const detail = (detailRes.success && detailRes.data ? detailRes.data : row) as TableRow;
  const evidence = approvalEvidence(detail);
  const uncounted = Number(evidence.uncountedCount || 0);
  if (uncounted > 0) {
    notify.warning({ message: `尚有${uncounted}行未盘点；空白不等于账实一致。`, duration: 4000 });
    return;
  }
  await confirmBox(
    `确认提交盘点任务 ${detail.stocktakeNo || detail.id} 审批？\n`
      + `仓库：${warehouseName(String(detail.warehouseId))}\n`
      + `盘点基准：${formatBusinessDateTime(detail.inventoryCutoffAt)}\n`
      + `执行开始：${formatBusinessDateTime(detail.countingStartedAt)}\n`
      + `对账回溯：${formatBusinessDateTime(detail.reconciliationStartAt)} 至 ${formatBusinessDateTime(detail.reconciliationEndAt)}\n`
      + `会计期间：${detail.periodMonth}；已盘${evidence.countedCount || 0}批，未盘0；`
      + `一致${evidence.matchCount || 0}、盘盈${evidence.surplusCount || 0}、盘亏${evidence.shortageCount || 0}`,
    '提交审批',
    { confirmButtonText: '确认提交', cancelButtonText: '取消', type: 'warning' }
  ).catch(() => { throw new Error('cancel'); });

  submitLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/stocktakes/${row.id}/submit`, {});
    if (res.success) {
      // 未配置盘点审批流的工厂会直接通过, 后端 message 会如实说明是"已提交审批"还是"已直接通过";
      // 前端不能一律报"已提交 OA 审批", 否则操作员会去审批中心空等一张不存在的单子.
      notify.success({ message: res.message || '已提交 OA 审批', duration: 3000 });
      const workflowInstanceId = String(res.data?.workflowInstanceId || '');
      await loadData();
      if (workflowInstanceId) {
        await router.push({ path: '/workflow/pending', query: { moduleCode: 'INVENTORY_ADJUSTMENT', instanceId: workflowInstanceId } });
      }
    } else {
      notify.error({ message: res.message || '提交失败', duration: 0, showClose: true });
    }
  } catch (e) {
    if (String((e as Error).message) !== 'cancel') {
      notify.error({ message: String((e as Error).message || '提交失败'), duration: 0, showClose: true });
    }
  } finally {
    submitLoading.value = false;
  }
}

function goToApprovalCenter(row: TableRow) {
  const instanceId = String(row.workflowInstanceId || '');
  void router.push({
    path: '/workflow/pending',
    query: { moduleCode: 'INVENTORY_ADJUSTMENT', ...(instanceId ? { instanceId } : {}) },
  });
}

// ────────────────────────────────────────────────────────────────────────────
// Approve dialog (财务审批)
// ────────────────────────────────────────────────────────────────────────────
const approveDialogVisible = ref(false);
const approveLoading = ref(false);
const approveRow = ref<TableRow | null>(null);
const approveNote = ref('');

async function openApproveDialog(row: TableRow) {
  const res = await get(`/${factoryId.value}/stocktakes/${row.id}`);
  approveRow.value = (res.success && res.data ? res.data : row) as TableRow;
  approveNote.value = '';
  approveDialogVisible.value = true;
}

async function submitApprove() {
  if (!approveRow.value) return;
  approveLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/stocktakes/${approveRow.value.id}/approve`, {
      notes: approveNote.value,
      expectedVersion: approveRow.value.version,
    });
    if (res.success) {
      notify.success({ message: '审批通过', duration: 3000 });
      approveDialogVisible.value = false;
      loadData();
    } else {
      notify.error({ message: res.message || '审批失败', duration: 0, showClose: true });
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '审批失败'), duration: 0, showClose: true });
  } finally {
    approveLoading.value = false;
  }
}

// ────────────────────────────────────────────────────────────────────────────
// Reject dialog
// ────────────────────────────────────────────────────────────────────────────
const rejectDialogVisible = ref(false);
const rejectLoading = ref(false);
const rejectRow = ref<TableRow | null>(null);
const rejectReasonSelect = ref('');
const rejectReasonOther = ref('');

const rejectReasonOptions = [
  { value: 'DATA_ERROR', label: '数据填写有误' },
  { value: 'INCOMPLETE', label: '盘点不完整' },
  { value: 'WRONG_PERIOD', label: '月份不符' },
  { value: 'WAREHOUSE_MISMATCH', label: '仓库信息有误' },
  { value: 'OTHER', label: '其他' },
];

function openRejectDialog(row: TableRow) {
  rejectRow.value = row;
  rejectReasonSelect.value = '';
  rejectReasonOther.value = '';
  rejectDialogVisible.value = true;
}

async function submitReject() {
  if (!rejectRow.value) return;
  const reason = rejectReasonSelect.value === 'OTHER'
    ? rejectReasonOther.value.trim()
    : rejectReasonOptions.find((o) => o.value === rejectReasonSelect.value)?.label || '';
  if (!reason) {
    notify.warning({ message: '请选择驳回原因', duration: 3000 });
    return;
  }
  rejectLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/stocktakes/${rejectRow.value.id}/reject`, { reason });
    if (res.success) {
      notify.success({ message: '已驳回', duration: 3000 });
      rejectDialogVisible.value = false;
      loadData();
    } else {
      notify.error({ message: res.message || '驳回失败', duration: 0, showClose: true });
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '驳回失败'), duration: 0, showClose: true });
  } finally {
    rejectLoading.value = false;
  }
}

// ────────────────────────────────────────────────────────────────────────────
// Cancel unsubmitted stocktake
// ────────────────────────────────────────────────────────────────────────────
const cancelDialogVisible = ref(false);
const cancelLoading = ref(false);
const cancelRow = ref<TableRow | null>(null);
const cancelReasonSelect = ref('');
const cancelReasonOther = ref('');
const cancelError = ref('');

const cancelReasonOptions = [
  { value: 'DUPLICATE_TASK', label: '重复发起盘点' },
  { value: 'WRONG_WAREHOUSE', label: '仓库选择有误' },
  { value: 'WRONG_PERIOD', label: '盘点月份有误' },
  { value: 'PLAN_CHANGED', label: '盘点计划已调整' },
  { value: 'OTHER', label: '其他' },
];

function openCancelDialog(row: TableRow) {
  if (!canCancelStocktake(row)) return;
  cancelRow.value = row;
  cancelReasonSelect.value = '';
  cancelReasonOther.value = '';
  cancelError.value = '';
  cancelDialogVisible.value = true;
}

function resolveCancelReason(): string {
  return cancelReasonSelect.value === 'OTHER'
    ? cancelReasonOther.value.trim()
    : cancelReasonOptions.find((option) => option.value === cancelReasonSelect.value)?.label || '';
}

async function submitCancel() {
  const row = cancelRow.value;
  if (!row || cancelLoading.value) return;
  const reason = resolveCancelReason();
  if (!reason) {
    cancelError.value = '请选择取消原因；如选择“其他”，请填写具体说明。';
    return;
  }
  cancelLoading.value = true;
  cancelError.value = '';
  try {
    const res = await post(`/${factoryId.value}/stocktakes/${row.id}/cancel`, {
      reason,
      expectedVersion: row.version,
    });
    if (!res.success || String(res.data?.status || '') !== 'CANCELLED') {
      const message = res.success
        ? '取消未完成：服务器没有返回已取消状态，请保持窗口打开并重试。'
        : (res.message || '取消失败，请保持窗口打开并重试。');
      cancelError.value = message;
      notify.error({ message, duration: 0, showClose: true });
      return;
    }
    notify.success('盘点任务已取消，库存未发生变化');
    cancelDialogVisible.value = false;
    await loadData();
    if (detailDialogVisible.value && detailData.value?.id === row.id) {
      await openDetail({ ...row, ...(res.data as TableRow) });
    }
  } catch (error: unknown) {
    const response = (error as { response?: { data?: { message?: string } } })?.response?.data;
    const message = response?.message || (error instanceof Error ? error.message : '取消失败，请保持窗口打开并重试。');
    cancelError.value = message;
    notify.error({ message, duration: 0, showClose: true });
  } finally {
    cancelLoading.value = false;
  }
}

// ────────────────────────────────────────────────────────────────────────────
// Apply diff to inventory (财务审批后)
// ────────────────────────────────────────────────────────────────────────────
const applyLoading = ref(false);

async function applyDiff(row: TableRow) {
  const detailRes = await get(`/${factoryId.value}/stocktakes/${row.id}`);
  const detail = (detailRes.success && detailRes.data ? detailRes.data : row) as TableRow;
  const evidence = approvalEvidence(detail);
  const zeroDifference = !evidence.inventoryImpact;
  await confirmBox(
    zeroDifference
      ? `确认应用盘点 ${detail.stocktakeNo || detail.id}？\n`
        + `${evidence.matchCount || evidence.countedCount || 0}行账实一致，本次库存调整为0；应用后完成盘点并锁定审计记录。`
      : `确认将盘点 ${detail.stocktakeNo || detail.id} 的差异应用到库存？\n`
        + `仓库：${warehouseName(String(detail.warehouseId))}\n`
        + `盘盈：${formatGroupedQuantity(evidence.surplusQuantityByUnit)}；`
        + `盘亏：${formatGroupedQuantity(evidence.shortageQuantityByUnit)}\n`
        + '此操作会调整实际库存数量，不可撤销。',
    '应用盘点差异',
    { confirmButtonText: '确认应用', cancelButtonText: '取消', type: 'warning' }
  ).catch(() => { throw new Error('cancel'); });

  applyLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/stocktakes/${row.id}/apply`, {
      expectedVersion: detail.version,
    });
    if (res.success) {
      notify.success({
        message: zeroDifference ? '盘点已完成，库存无调整' : '盘点差异已应用到库存',
        duration: 3000,
      });
      loadData();
    } else {
      notify.error({ message: res.message || '应用失败', duration: 0, showClose: true });
    }
  } catch (e) {
    if (String((e as Error).message) !== 'cancel') {
      notify.error({ message: String((e as Error).message || '应用失败'), duration: 0, showClose: true });
    }
  } finally {
    applyLoading.value = false;
  }
}

const recountLoading = ref(false);

async function recountAfterDrift(row: TableRow) {
  let detail: TableRow;
  try {
    const detailRes = await get(`/${factoryId.value}/stocktakes/${row.id}`);
    if (!detailRes.success || !detailRes.data) {
      throw new Error(detailRes.message || '盘点详情加载失败，无法确认版本');
    }
    detail = detailRes.data as TableRow;
  } catch (e) {
    notify.error({
      message: String((e as Error).message || '盘点详情加载失败，无法发起重盘'),
      duration: 0, showClose: true,
    });
    return;
  }

  let reason: string;
  try {
    const prompt = await promptBox(
      '系统会先复核盘点快照与当前库存；只有确认发生漂移时才会保留原审批证据并新建盘点任务。',
      '漂移后重新盘点',
      {
        confirmButtonText: '确认重盘',
        cancelButtonText: '取消',
        inputPlaceholder: '请填写本次库存漂移原因',
        inputValidator: (value: string) => value.trim() ? true : '重盘原因不能为空',
        inputErrorMessage: '重盘原因不能为空',
        type: 'warning',
      },
    );
    reason = prompt.value.trim();
  } catch {
    return;
  }

  recountLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/stocktakes/${row.id}/recount-after-drift`, {
      expectedVersion: detail.version,
      reason,
    });
    if (res.success && res.data) {
      notify.success('已保留原审批证据并发起新的盘点任务');
      await loadData();
      await openDetail(res.data as TableRow);
    } else {
      notify.error({ message: res.message || '重新盘点失败', duration: 0, showClose: true });
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '重新盘点失败'), duration: 0, showClose: true });
  } finally {
    recountLoading.value = false;
  }
}

// ────────────────────────────────────────────────────────────────────────────
// Init
// ────────────────────────────────────────────────────────────────────────────
onMounted(async () => {
  loadPendingDefectCounts();
  await loadWarehouses();
  await loadData();
  // Dashboard onboarding 引导「期初建账」深链 (?openEntry=1) — 直接弹出期初建账对话框,
  // 不用新用户自己再摸索"批量导入盘点"里那个不起眼的勾选框 (fool-proof Rule 5)。
  if (route.query.openEntry === '1' && canWrite.value) {
    openOpeningEntry();
  }
  // OA 审批中心「详情」深链 (?stocktakeId=...) —— 审批人点进来必须直接看到**那一单**,
  // 而不是自己在列表里翻。2026-08-25 之前库存调整根本没接详情页, 厂长点「详情」
  // 只得到「暂未接入单据详情页」, 却被要求批准一次真实的库存数量调整。
  const deepLinkId = route.query.stocktakeId;
  if (typeof deepLinkId === 'string' && deepLinkId) {
    const target = tableData.value.find((row: TableRow) => row.id === deepLinkId);
    if (target) {
      openDetail(target);
    } else {
      // ⛔ 不静默失败: 说清是「这一单不在当前筛选/页里」, 而不是让人以为点坏了。
      notify.warning('未在当前列表中找到该盘点单，请调整状态筛选或翻页后重试');
    }
  }
});
</script>

<template>
  <div class="page-container">
    <div class="page-header">
      <h2>盘点任务管理</h2>
      <div class="header-actions">
        <CompatSelect
          v-model="statusFilter"
          placeholder="全部状态"
          clearable
          style="width: 160px; margin-right: 12px"
          @change="handleFilterChange"
        >
          <CompatOption v-for="(v, k) in statusMap" :key="k" :label="v.label" :value="k" />
        </CompatSelect>
        <CompatButton icon="i-lucide-refresh-cw" @click="loadData">刷新</CompatButton>
        <CompatButton v-if="canWrite" icon="i-lucide-upload" @click="openBulkDialog">
          批量导入盘点
        </CompatButton>
        <CompatButton v-if="canWrite" type="success" icon="i-lucide-plus" @click="openOpeningEntry">
          期初建账/期初入库
        </CompatButton>
        <CompatButton v-if="canWrite" type="primary" icon="i-lucide-plus" @click="openInitiateDialog">
          发起盘点
        </CompatButton>
      </div>
    </div>

    <!-- 月度提示 -->
    <CompatAlert
      v-if="!hasThisMonthTask && !loading"
      :title="`本月 (${currentMonth}) 尚未创建盘点任务，建议每月发起一次盘点。`"
      type="warning"
      show-icon
      :closable="false"
      style="margin-bottom: 16px"
    />

    <!-- 结单未清点不良品 —— 补录待办 -->
    <CompatAlert
      v-if="pendingDefectLoadError"
      type="error"
      show-icon
      :closable="false"
      :title="pendingDefectLoadError"
      style="margin-bottom: 16px"
    >
      <CompatButton type="danger" link @click="loadPendingDefectCounts">重试加载待办</CompatButton>
    </CompatAlert>
    <CompatAlert
      v-if="pendingDefectCounts.length > 0"
      type="warning"
      class="pending-defect-alert"
      show-icon
      :closable="false"
      style="margin-bottom: 16px"
    >
      <template #title>
        有 {{ pendingDefectCounts.length }} 个已结单的计划没填不良品数，盘点时需要补录
      </template>
      <div style="margin-top: 8px; width: 100%">
        <CompatTable :data="pendingDefectCounts" border max-height="360" style="width: 100%">
          <CompatTableColumn prop="planNumber" label="计划单号" min-width="220" />
          <CompatTableColumn prop="actualFinishedQuantity" label="实际产量" width="110" />
          <CompatTableColumn prop="quantityUnit" label="单位" width="80" />
          <CompatTableColumn label="原因" width="180">
            <template #default="{ row }">
              <!-- 两种「没回答」不合并: 存量是流程当时没这一问, NOT_COUNTED 是人主动选的 -->
              <CompatTag v-if="row.reason === 'NEVER_ASKED'" type="info" size="small">
                结单时流程未问
              </CompatTag>
              <CompatTag v-else type="warning" size="small">已选「未清点」</CompatTag>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="settledAt" label="结单时间" min-width="180">
            <template #default="{ row }">
              <span class="nowrap-cell">{{ formatCompactDateTime(row.settledAt) }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn v-if="canWrite" label="操作" width="110" fixed="right">
            <template #default="{ row }">
              <CompatButton type="primary" link @click="openDefectDialog(row)">补录</CompatButton>
            </template>
          </CompatTableColumn>
        </CompatTable>
      </div>
    </CompatAlert>

    <CompatDialog v-model="defectDialogVisible" title="补录不良品清点结果" width="520px">
      <template v-if="defectDialogRow">
        <CompatDescriptions :column="1" border size="small" style="margin-bottom: 16px">
          <CompatDescriptionsItem label="计划单号">{{ defectDialogRow.planNumber }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="实际产量">
            {{ defectDialogRow.actualFinishedQuantity }} {{ countDisplayUnit(String(defectDialogRow.quantityUnit || '')) }}
          </CompatDescriptionsItem>
        </CompatDescriptions>
        <CompatForm label-width="130px">
          <CompatFormItem label="清点结论" required>
            <CompatRadioGroup v-model="defectOutcome">
              <CompatRadio label="COUNTED">有不良品</CompatRadio>
              <CompatRadio label="NONE_CONFIRMED">已清点确认零</CompatRadio>
            </CompatRadioGroup>
          </CompatFormItem>
          <CompatFormItem label="不良品数量" :required="defectOutcome === 'COUNTED'">
            <CompatInputNumber v-model="defectQuantity" :min="0" :precision="2" :disabled="defectOutcome !== 'COUNTED'" />
            <span class="unit-suffix" style="margin-left: 8px">{{ countDisplayUnit(String(defectDialogRow.quantityUnit || '')) || '单位' }}</span>
            <div class="field-hint">选择“已清点确认零”时数量固定为 0，无需填写。</div>
          </CompatFormItem>
        </CompatForm>
        <CompatAlert v-if="defectError" type="error" show-icon :closable="false" :title="defectError" />
      </template>
      <template #footer>
        <CompatButton @click="defectDialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="defectSubmitting"
          :disabled="defectOutcome === 'COUNTED' && (!defectQuantity || defectQuantity <= 0)"
          @click="submitDefectCount">确认补录</CompatButton>
      </template>
    </CompatDialog>

    <!-- 暂存提示 -->
    <CompatAlert
      type="info"
      show-icon
      :closable="false"
      title="盘点数量录入后暂存，批准后才正式生效调整库存。"
      style="margin-bottom: 16px"
    />

    <UCard class="page-card">
      <CompatTable :loading="loading" :data="tableData" row-key="id" stripe>
        <CompatTableColumn label="盘点单号" min-width="200">
          <template #default="{ row }">
            <span>{{ row.stocktakeNo }}</span>
            <CompatTag v-if="row.importMode === 'OPENING'" type="warning" size="small" effect="dark" style="margin-left: 6px">期初建账</CompatTag>
            <CompatTag v-else-if="row.importMode === 'NORMAL'" type="info" size="small" style="margin-left: 6px">批量导入</CompatTag>
            <CompatTag v-else-if="row.inventoryScope === 'FINISHED_GOODS'" type="success" size="small" effect="plain" style="margin-left: 6px">成品</CompatTag>
            <CompatTag v-else type="info" size="small" effect="plain" style="margin-left: 6px">原料</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="仓库" min-width="120">
          <template #default="{ row }">{{ warehouseName(String(row.warehouseId)) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="盘点基准时间" min-width="190">
          <template #default="{ row }">
            {{ formatBusinessDateTime(row.inventoryCutoffAt || row.initiatedAt) }}
            <CompatTag v-if="row.historicalTimingFallback" size="small" type="info">历史回显</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="状态" width="110">
          <template #default="{ row }">
            <CompatTag :type="(statusMap[String(row.status)]?.type as 'info' | 'warning' | 'success' | 'danger') || 'info'" size="small">
              {{ statusMap[String(row.status)]?.label || row.status }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="发起人" min-width="150">
          <template #default="{ row }">{{ userDisplayName(row.initiatedByDisplay) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="发起时间" prop="initiatedAt" min-width="160">
          <template #default="{ row }">
            {{ formatBusinessDateTime(row.initiatedAt) }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="审批人" prop="approvedBy" width="110">
          <template #default="{ row }">{{ row.approvedBy == null && !row.approvedByDisplay ? '—' : userDisplayName(row.approvedByDisplay) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="280" fixed="right">
          <template #default="{ row }">
            <CompatButton size="small" icon="i-lucide-eye" @click="openDetail(row)">查看</CompatButton>
            <!-- 录入数量: INITIATED or COUNTING -->
            <CompatButton
              v-if="canWrite && (row.status === 'INITIATED' || row.status === 'COUNTING')"
              size="small"
              type="primary"
              icon="i-lucide-pencil"
              @click="openCountDialog(row)"
            >录入</CompatButton>
            <!-- 提交审批: INITIATED or COUNTING -->
            <CompatButton
              v-if="canWrite && (row.status === 'INITIATED' || row.status === 'COUNTING')"
              size="small"
              type="warning"
              :loading="submitLoading"
              @click="submitForApproval(row)"
            >提交审批</CompatButton>
            <CompatButton
              v-if="canCancelStocktake(row)"
              size="small"
              type="danger"
              @click="openCancelDialog(row)"
            >取消盘点</CompatButton>
            <CompatButton
              v-if="row.status === 'PENDING_APPROVAL'"
              size="small"
              type="primary"
              @click="goToApprovalCenter(row)"
            >前往 OA 审批中心</CompatButton>
            <!-- 应用差异: APPROVED -->
            <CompatButton
              v-if="canWrite && row.status === 'APPROVED'"
              size="small"
              type="danger"
              :loading="applyLoading"
              @click="applyDiff(row)"
            >应用差异</CompatButton>
            <CompatButton
              v-if="canWrite && row.status === 'APPROVED'"
              size="small"
              type="warning"
              :loading="recountLoading"
              @click="recountAfterDrift(row)"
            >漂移后重盘</CompatButton>
            <CompatButton
              v-if="row.status === 'RECOUNT_REQUIRED' && row.recountStocktakeId"
              size="small"
              type="warning"
              @click="openRecountDetail(row.recountStocktakeId)"
            >查看新盘点</CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <div style="display: flex; justify-content: flex-end; margin-top: 16px">
        <CompatPagination
          v-model:current-page="pagination.page"
          :page-size="pagination.size"
          :total="pagination.total"
          layout="total, prev, pager, next"
          @current-change="handlePageChange"
        />
      </div>
    </UCard>

    <!-- ──────────────── Initiate Dialog ──────────────── -->
    <CompatDialog v-model="initiateDialogVisible" title="发起盘点任务" width="640px">
      <!-- 防呆 Rule 1: 月底约束在弹窗打开时立即展示, 不等填完表单点提交才报错 -->
      <!-- 防呆 Rule 5 (无 dead-end): 约束挡住时给出临时盘点出口, 不是纯粹拒绝 -->
      <CompatAlert
        v-if="initiateConstraint && !initiateConstraint.canInitiateToday"
        type="warning"
        show-icon
        :closable="false"
        :title="`本月常规盘点只能在每月${initiateConstraint.monthEndThreshold}日后发起（下次可发起日期: ${initiateConstraint.nextAllowedDate}）`"
        style="margin-bottom: 8px"
      >
        <template #default>
          如需临时/专项清点（疑似失窃、货物损坏等），勾选下方【临时盘点】并填写原因即可立即发起。
        </template>
      </CompatAlert>
      <CompatAlert
        v-else-if="initiateConstraint && initiateConstraint.canInitiateToday"
        type="success"
        show-icon
        :closable="false"
        title="今天可以发起本月盘点"
        style="margin-bottom: 16px"
      />
      <CompatForm label-width="100px">
        <CompatFormItem label="盘点范围" required>
          <CompatRadioGroup v-model="initiateForm.inventoryScope">
            <CompatRadioButton value="RAW_MATERIAL">原料库存</CompatRadioButton>
            <CompatRadioButton value="FINISHED_GOODS">成品库存</CompatRadioButton>
          </CompatRadioGroup>
          <div class="field-hint">在制品请使用“半成品盘点”；这里按所选范围生成对应批次快照。</div>
        </CompatFormItem>
        <CompatFormItem label="盘点仓库" required>
          <CompatSelect v-model="initiateForm.warehouseId" placeholder="选择仓库" style="width: 100%">
            <CompatOption v-for="w in warehouses" :key="String(w.id)" :label="String(w.name)" :value="String(w.id)">
              <span>{{ w.name }}</span>
              <CompatTag
                v-if="wBadgeLabel(w.type)"
                size="small"
                :style="{ marginLeft: '8px', fontSize: '11px', color: wBadgeTextColor(w.type), backgroundColor: wBadgeColor(w.type) }"
                effect="dark"
              >{{ wBadgeLabel(w.type) }}</CompatTag>
            </CompatOption>
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="盘点基准时间">
          <CompatInput :model-value="formatBusinessDateTime(initiateConstraint?.serverNow)" disabled />
          <div class="field-hint">当前仅为服务器时间预览；创建事务内会生成并锁定最终基准时间。</div>
        </CompatFormItem>
        <CompatFormItem label="对账回溯范围" required>
          <CompatSelect v-model="initiateForm.reconciliationPreset" style="width: 100%">
            <CompatOption v-for="opt in reconciliationPresetOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem v-if="initiateForm.reconciliationPreset === 'CUSTOM'" label="自定义范围" required>
          <CompatDatePicker
            v-model="initiateForm.reconciliationRange"
            type="datetimerange"
            value-format="YYYY-MM-DDTHH:mm:ss"
            range-separator="至（结束锁定为基准时间）"
            start-placeholder="回溯开始时间"
            end-placeholder="盘点基准时间（锁定）"
            style="width: 100%"
            @change="(val) => onReconciliationRangeChange(Array.isArray(val) ? val.map(String) : null)"
          />
        </CompatFormItem>
        <CompatFormItem label="会计期间">
          <CompatInput :model-value="initiateConstraint?.periodMonth || currentMonth" disabled style="width: 160px" />
          <span class="field-hint">由盘点基准时间自动派生，不可修改</span>
        </CompatFormItem>
        <CompatFormItem label="备注">
          <CompatInput v-model="initiateForm.notes" type="textarea" :rows="2" placeholder="可选" />
        </CompatFormItem>
        <!-- 临时/专项盘点出口: 只在月底约束挡住时展示, 平时常规发起不打扰 -->
        <CompatFormItem v-if="initiateConstraint && !initiateConstraint.canInitiateToday" label="临时盘点">
          <CompatCheckbox v-model="initiateForm.adHoc">
            本次为临时盘点（如疑似失窃/损坏，需专项清点）
          </CompatCheckbox>
        </CompatFormItem>
        <CompatFormItem v-if="initiateForm.adHoc" label="临时盘点原因" required>
          <CompatSelect v-model="initiateForm.adHocReasonSelect" placeholder="选择原因" style="width: 100%">
            <CompatOption v-for="opt in adHocReasonOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem v-if="initiateForm.adHoc && initiateForm.adHocReasonSelect === 'OTHER'" label="补充说明" required>
          <CompatInput v-model="initiateForm.adHocReasonOther" type="textarea" :rows="2" placeholder="请填写具体原因" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="initiateDialogVisible = false">取消</CompatButton>
        <CompatTooltip
          :disabled="!initiateConstraint || initiateConstraint.canInitiateToday || adHocReasonValid"
          :content="initiateConstraint ? `本月常规盘点只能在每月${initiateConstraint.monthEndThreshold}日后发起（下次可发起日期: ${initiateConstraint.nextAllowedDate}）；或勾选【临时盘点】并填写原因立即发起` : ''"
        >
          <CompatButton
            type="primary"
            :loading="initiateLoading"
            :disabled="!!initiateConstraint && !initiateConstraint.canInitiateToday && !adHocReasonValid"
            @click="submitInitiate"
          >确认发起</CompatButton>
        </CompatTooltip>
      </template>
    </CompatDialog>

    <!-- 批量导入盘点 -->
    <CompatDialog v-model="bulkDialogVisible" :title="bulkDialogTitle" width="900px">
      <CompatForm label-width="110px">
        <CompatFormItem label="盘点仓库" required>
          <CompatSelect v-model="bulkForm.warehouseId" placeholder="选择仓库" style="width: 320px" @change="bulkPreview = null">
            <CompatOption v-for="w in warehouses" :key="String(w.id)" :label="String(w.name)" :value="String(w.id)">
              <span>{{ w.name }}</span>
              <CompatTag
                v-if="wBadgeLabel(w.type)"
                size="small"
                :style="{ marginLeft: '8px', fontSize: '11px', color: wBadgeTextColor(w.type), backgroundColor: wBadgeColor(w.type) }"
                effect="dark"
              >{{ wBadgeLabel(w.type) }}</CompatTag>
            </CompatOption>
          </CompatSelect>
          <CompatButton icon="i-lucide-download" style="margin-left: 12px" @click="downloadBulkTemplate">
            下载当前库存模板
          </CompatButton>
        </CompatFormItem>
        <CompatFormItem label="盘点月份" required>
          <CompatInput v-model="bulkForm.periodMonth" placeholder="YYYY-MM" style="width: 160px" />
          <span style="margin-left: 8px; color: var(--cs-muted); font-size: 12px">格式: 2026-06</span>
        </CompatFormItem>
        <CompatFormItem label="期初建账">
          <CompatCheckbox v-model="bulkForm.openingMode" @change="(val) => onOpeningModeChange(Boolean(val))">
            本次为期初建账（第一次给系统录入库存）
          </CompatCheckbox>
        </CompatFormItem>
        <!-- fool-proof Rule 3: 说人话在前, 会计术语收进可展开的次要说明里 (不是主文案) -->
        <div v-if="bulkForm.openingMode" style="margin: 0 0 12px 110px; max-width: 760px; color: var(--cs-muted); font-size: 13px; line-height: 1.7">
          期初建账 = 告诉系统你工厂<b>现在仓库里已经有多少</b>原料/调料，系统从这个数量开始记账。
          只要填 <b>物料 + 数量</b> 就行（单价可以不填，不填就只记数量、不算钱），<b>不会产生要付的钱（应付款）</b>——
          跟「采购入库」不一样，这只是把你已经有的库存"登记"进系统。
          <CompatPopover placement="right" width="380" trigger="click">
            <template #reference>
              <CompatLink type="primary" :underline="false" style="font-size: 12px; margin-left: 4px">会计科目说明 ▸</CompatLink>
            </template>
            <div style="font-size: 12px; color: var(--cs-muted); line-height: 1.7">
              系统内部会自动记一笔期初凭证：<b>借 1403 原材料 / 贷 4001 实收资本</b>。
              不计入营业外收入（不会虚增本期利润），也不产生采购应付款。
              诚实-null：没填单价的物料只建数量，不计入凭证金额。
            </div>
          </CompatPopover>
        </div>

        <!-- 期初建账: 两种录入方式 — 逐条录入(推荐, 不用 Excel) / Excel 批量导入(一次导入很多条) -->
        <template v-if="bulkForm.openingMode">
          <CompatTabs v-model="openingEntryMode" style="margin: 0 0 4px 110px">
            <CompatTabPane label="逐条录入（推荐，不用 Excel）" name="ROWS">
              <CompatAlert type="info" :closable="false" show-icon style="margin-bottom: 10px">
                一条一条填：选物料、填数量，点「添加一行」可以继续填下一个。填完点下面「预览比对」核对，再「确认导入」。
              </CompatAlert>
              <CompatTable :data="openingRows" size="small" border style="margin-bottom: 10px">
                <CompatTableColumn label="大类" width="100">
                  <template #default="{ row }">
                    <CompatSelect v-model="row._bigCategory" size="small" style="width: 100%">
                      <CompatOption v-for="opt in BIG_CATEGORY_OPTIONS" :key="opt.value" :label="opt.label" :value="opt.value" />
                    </CompatSelect>
                  </template>
                </CompatTableColumn>
                <CompatTableColumn label="物料" min-width="200">
                  <template #header><span style="color: var(--cs-danger)">*</span> 物料</template>
                  <template #default="{ row, $index }">
                    <CompatSelect
                      v-model="row.materialTypeId"
                      placeholder="选择物料"
                      filterable
                      size="small"
                      style="width: 100%"
                      :loading="materialOptionsLoading"
                      @change="(val) => handleOpeningMaterialChange($index, String(val ?? ''))"
                    >
                      <CompatOption
                        v-for="m in materialsForOpeningRow(row)"
                        :key="m.id"
                        :label="`${m.name} (${m.code})`"
                        :value="m.id"
                      />
                    </CompatSelect>
                  </template>
                </CompatTableColumn>
                <CompatTableColumn label="数量" width="150">
                  <template #header><span style="color: var(--cs-danger)">*</span> 数量</template>
                  <template #default="{ row }">
                    <CompatInputNumber v-model="row.quantity" :min="0" :precision="6" size="small" style="width: 130px" placeholder="期初数量" />
                  </template>
                </CompatTableColumn>
                <CompatTableColumn label="单位" width="90">
                  <template #default="{ row }">
                    <CompatInput v-model="row.unit" size="small" placeholder="kg" />
                  </template>
                </CompatTableColumn>
                <CompatTableColumn label="单价（可不填）" width="150">
                  <template #default="{ row }">
                    <CompatInputNumber v-model="row.unitPrice" :min="0" :precision="2" size="small" style="width: 130px" placeholder="不填=不算钱" />
                  </template>
                </CompatTableColumn>
                <CompatTableColumn label="" width="60" fixed="right">
                  <template #default="{ $index }">
                    <CompatButton size="small" text type="danger" icon="i-lucide-trash-2" @click="removeOpeningRow($index)" />
                  </template>
                </CompatTableColumn>
              </CompatTable>
              <CompatButton icon="i-lucide-plus" @click="addOpeningRow">添加一行</CompatButton>
            </CompatTabPane>
            <CompatTabPane label="Excel 批量导入（一次导入很多条）" name="EXCEL">
              <CompatFormItem label="填好的表格" label-width="90px">
                <div class="bulk-upload">
                  <input
                    ref="bulkFileInputOpening"
                    type="file"
                    accept=".xlsx,.xls"
                    class="bulk-file-input"
                    @change="onBulkInputChange"
                  />
                  <CompatButton icon="i-lucide-upload" @click="bulkFileInputOpening?.click()">选择文件</CompatButton>
                  <span v-if="bulkFile" class="bulk-file-name">{{ bulkFile.name }}</span>
                  <span style="color: var(--cs-muted); font-size: 12px">仅 .xlsx/.xls，请使用上方「下载当前库存模板」的文件填写「实盘数量」列</span>
                </div>
              </CompatFormItem>
            </CompatTabPane>
          </CompatTabs>
        </template>

        <!-- 常规批量导入盘点 (非期初建账): 只有 Excel 一种方式, 保持原样 -->
        <CompatFormItem v-if="!bulkForm.openingMode" label="填好的表格" required>
          <div class="bulk-upload">
            <input
              ref="bulkFileInputRegular"
              type="file"
              accept=".xlsx,.xls"
              class="bulk-file-input"
              @change="onBulkInputChange"
            />
            <CompatButton icon="i-lucide-upload" @click="bulkFileInputRegular?.click()">选择文件</CompatButton>
            <span v-if="bulkFile" class="bulk-file-name">{{ bulkFile.name }}</span>
            <span style="color: var(--cs-muted); font-size: 12px">仅 .xlsx/.xls，请使用上方导出的模板填写「实盘数量」列</span>
          </div>
        </CompatFormItem>
      </CompatForm>

      <!-- 比对报告 -->
      <div v-if="bulkPreview">
        <CompatDivider content-position="left">
          比对报告（仓库：{{ bulkPreview.warehouseName }}）
        </CompatDivider>
        <div style="margin-bottom: 10px; display: flex; gap: 16px; flex-wrap: wrap; font-size: 13px">
          <span>数据行：<b>{{ bulkPreview.totalRows }}</b></span>
          <span>匹配：<b>{{ bulkPreview.matchedCount }}</b></span>
          <CompatTag type="success" size="small">盘盈 {{ bulkPreview.surplusCount }}</CompatTag>
          <CompatTag type="danger" size="small">盘亏 {{ bulkPreview.shortageCount }}</CompatTag>
          <CompatTag type="info" size="small">一致 {{ bulkPreview.matchCount }}</CompatTag>
          <CompatTag size="small">未盘点 {{ bulkPreview.skippedCount }}</CompatTag>
          <CompatTag v-if="bulkForm.openingMode && (bulkPreview.willCreateCount || 0) > 0" type="warning" size="small" effect="dark">
            将新建 {{ bulkPreview.willCreateCount }}
          </CompatTag>
          <CompatTag v-if="bulkPreview.errorCount > 0" type="warning" size="small">失败 {{ bulkPreview.errorCount }}</CompatTag>
        </div>

        <!-- 匹配失败（诚实上报，不静默丢弃）-->
        <CompatAlert
          v-if="bulkPreview.errorCount > 0"
          type="warning"
          :closable="false"
          show-icon
          style="margin-bottom: 10px"
          :title="`有 ${bulkPreview.errorCount} 行未能匹配，请核对后修正（其余匹配行仍可确认导入）`"
        />
        <CompatTable v-if="bulkPreview.errorCount > 0" :data="bulkPreview.errors" size="small" max-height="160" border style="margin-bottom: 12px">
          <CompatTableColumn label="行号" prop="rowNumber" width="70" />
          <CompatTableColumn label="批次号" prop="batchNumber" width="180" />
          <CompatTableColumn label="物料名称" prop="materialName" width="140" />
          <CompatTableColumn label="失败原因" prop="reason" min-width="240" />
        </CompatTable>

        <CompatTable :data="bulkPreview.matchedLines" size="small" max-height="300" border>
          <CompatTableColumn label="物料名称" prop="materialName" min-width="130" />
          <CompatTableColumn label="批次号" min-width="170">
            <template #default="{ row }">
              <span v-if="row.willCreate" style="color: var(--cs-muted)">（新建，自动生成）</span>
              <span v-else>{{ row.batchNumber }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="账面数量" prop="systemQty" width="100" align="right" />
          <CompatTableColumn label="实盘数量" width="100" align="right">
            <template #default="{ row }">{{ row.actualQty ?? '—' }}</template>
          </CompatTableColumn>
          <CompatTableColumn label="差异" width="100" align="right">
            <template #default="{ row }">{{ row.differenceQty ?? '—' }}</template>
          </CompatTableColumn>
          <CompatTableColumn v-if="bulkForm.openingMode" label="单价" width="90" align="right">
            <template #default="{ row }">
              <span v-if="row.willCreate">{{ row.unitPrice != null ? row.unitPrice : '无单价' }}</span>
              <span v-else style="color: var(--cs-muted)">—</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="单位" prop="unit" width="70" />
          <CompatTableColumn label="盈亏" width="100">
            <template #default="{ row }">
              <CompatTag v-if="row.willCreate" type="warning" size="small" effect="dark">将新建</CompatTag>
              <CompatTag v-else :type="diffTypeTag(row.differenceType)" size="small">{{ diffTypeLabel(row.differenceType) }}</CompatTag>
            </template>
          </CompatTableColumn>
        </CompatTable>
      </div>

      <template #footer>
        <CompatButton @click="bulkDialogVisible = false">取消</CompatButton>
        <CompatButton :loading="bulkLoading" @click="runBulkPreview">预览比对</CompatButton>
        <CompatTooltip :content="bulkConfirmDisabledReason" :disabled="!bulkConfirmDisabledReason">
          <span
            class="bulk-confirm-trigger"
            :tabindex="bulkConfirmDisabledReason ? 0 : -1"
            :aria-label="bulkConfirmDisabledReason || undefined"
          >
            <CompatButton
              type="primary"
              :loading="bulkLoading"
              :disabled="!!bulkConfirmDisabledReason"
              @click="runBulkConfirm"
            >
              确认导入（创建盘点）
            </CompatButton>
          </span>
        </CompatTooltip>
      </template>
    </CompatDialog>

    <!-- ──────────────── Detail Dialog ──────────────── -->
    <CompatDialog v-model="detailDialogVisible" :title="`盘点详情 — ${detailData?.stocktakeNo || ''}`" width="820px">
      <template v-if="detailData">
        <div :aria-busy="detailLoading" class="detail-body">
          <div v-if="detailLoading" class="dialog-loading">
            <UIcon name="i-lucide-loader-2" class="size-4 animate-spin" />
          </div>
          <CompatAlert
            v-if="detailData.reportCorrectionWarningMessage"
            class="report-correction-warning"
            type="warning"
            show-icon
            :closable="false"
            :title="detailData.reportCorrectionWarningMessage"
            description="这里只提醒盘点人员重点核对实物，不会自动生成盘盈盘亏；请按现场实盘结果正常提交。"
          />

          <CompatCollapse
            v-if="Array.isArray(detailData.reportCorrectionWarnings) && detailData.reportCorrectionWarnings.length > 0"
            class="report-correction-audit"
          >
            <CompatCollapseItem
              v-for="correction in detailData.reportCorrectionWarnings"
              :key="correction.id"
              :title="`${correction.processCategory || '工序'} · ${correctionStatusLabel(correction.status)}`"
            >
              <CompatDescriptions :column="2" border size="small">
                <CompatDescriptionsItem label="计划 / 批次" :span="2">
                  {{ correction.productionPlanId || '—' }} / {{ correction.productionBatchId || '—' }}
                </CompatDescriptionsItem>
                <CompatDescriptionsItem label="实际产出">
                  {{ correctionValue(correction.originalOutputQuantity) }} → {{ correctionValue(correction.proposedOutputQuantity) }}
                </CompatDescriptionsItem>
                <CompatDescriptionsItem label="良品 / 不良品">
                  {{ correctionValue(correction.originalGoodQuantity) }} / {{ correctionValue(correction.originalDefectQuantity) }}
                  →
                  {{ correctionValue(correction.proposedGoodQuantity) }} / {{ correctionValue(correction.proposedDefectQuantity) }}
                </CompatDescriptionsItem>
                <CompatDescriptionsItem label="人员 / 工时">
                  {{ correctionValue(correction.originalTotalWorkers) }}人 / {{ correctionValue(correction.originalTotalWorkMinutes) }}分钟
                  →
                  {{ correctionValue(correction.proposedTotalWorkers) }}人 / {{ correctionValue(correction.proposedTotalWorkMinutes) }}分钟
                </CompatDescriptionsItem>
                <CompatDescriptionsItem label="审批状态">
                  <CompatTag type="warning" size="small">{{ correctionStatusLabel(correction.status) }}</CompatTag>
                </CompatDescriptionsItem>
                <CompatDescriptionsItem label="修正原因" :span="2">{{ correction.reason || '—' }}</CompatDescriptionsItem>
                <CompatDescriptionsItem label="修正人 / 时间" :span="2">
                  {{ userDisplayName(correction.submittedByName) }} / {{ formatBusinessDateTime(correction.submittedAt) }}
                </CompatDescriptionsItem>
                <CompatDescriptionsItem label="审批实例" :span="2">{{ correction.workflowInstanceId || '—' }}</CompatDescriptionsItem>
              </CompatDescriptions>
            </CompatCollapseItem>
          </CompatCollapse>

          <CompatDescriptions :column="2" border>
            <CompatDescriptionsItem label="盘点单号">{{ detailData.stocktakeNo }}</CompatDescriptionsItem>
            <CompatDescriptionsItem label="状态">
              <CompatTag :type="(statusMap[String(detailData.status)]?.type as 'info' | 'warning' | 'success' | 'danger') || 'info'" size="small">
                {{ statusMap[String(detailData.status)]?.label || detailData.status }}
              </CompatTag>
            </CompatDescriptionsItem>
            <CompatDescriptionsItem label="仓库">{{ warehouseName(String(detailData.warehouseId)) }}</CompatDescriptionsItem>
            <CompatDescriptionsItem label="盘点基准时间">
              {{ formatBusinessDateTime(detailData.inventoryCutoffAt || detailData.initiatedAt) }}
              <CompatTag v-if="detailData.historicalTimingFallback" size="small" type="info">历史数据回显</CompatTag>
            </CompatDescriptionsItem>
            <CompatDescriptionsItem label="会计期间">{{ detailData.periodMonth }}</CompatDescriptionsItem>
            <CompatDescriptionsItem label="执行开始">{{ formatBusinessDateTime(detailData.countingStartedAt) }}</CompatDescriptionsItem>
            <CompatDescriptionsItem label="对账回溯" :span="2">
              {{ formatBusinessDateTime(detailData.reconciliationStartAt) }} 至
              {{ formatBusinessDateTime(detailData.reconciliationEndAt || detailData.inventoryCutoffAt) }}
            </CompatDescriptionsItem>
            <CompatDescriptionsItem :label="t('common.userDisplay.initiator')">{{ userDisplayName(detailData.initiatedByDisplay) }}</CompatDescriptionsItem>
            <CompatDescriptionsItem label="发起时间">{{ formatBusinessDateTime(detailData.initiatedAt) }}</CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.approvedBy" label="审批人">
              {{ userDisplayName(detailData.approvedByDisplay) }}
              <CompatTag v-if="detailData.selfConfirmedZeroDifference" type="warning" size="small">零差异自确认</CompatTag>
            </CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.appliedAt" label="应用时间">{{ formatBusinessDateTime(detailData.appliedAt) }}</CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.cancelledBy" label="取消人">
              {{ userDisplayName(detailData.cancelledByDisplay) }}
            </CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.cancelledAt" label="取消时间">
              {{ formatBusinessDateTime(detailData.cancelledAt) }}
            </CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.cancelReason" label="取消原因" :span="2">
              <CompatText type="warning">{{ detailData.cancelReason }}</CompatText>
            </CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.rejectReason" label="驳回原因" :span="2">
              <CompatText type="danger">{{ detailData.rejectReason }}</CompatText>
            </CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.recountReason" label="重盘原因" :span="2">
              <CompatText type="warning">{{ detailData.recountReason }}</CompatText>
            </CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.recountStocktakeId" label="新盘点任务" :span="2">
              <CompatLink type="warning" @click="openRecountDetail(detailData.recountStocktakeId)">
                {{ detailData.recountStocktakeId }}
              </CompatLink>
            </CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.recountSourceStocktakeId" label="来源盘点任务" :span="2">
              {{ detailData.recountSourceStocktakeId }}
            </CompatDescriptionsItem>
            <CompatDescriptionsItem v-if="detailData.notes" label="备注" :span="2">{{ detailData.notes }}</CompatDescriptionsItem>
          </CompatDescriptions>

          <CompatAlert
            v-if="detailData.status === 'RECOUNT_REQUIRED'"
            type="warning"
            show-icon
            :closable="false"
            title="该盘点已归档为需重新盘点"
            description="原盘点快照、实盘数量和审批证据仅供历史追溯；库存未由该旧单自动应用，请查看并处理关联的新盘点任务。"
            style="margin-top: 20px"
          />

          <!-- 差异预览 (APPROVED / APPLIED / RECOUNT_REQUIRED，均为只读) -->
          <div v-if="detailData.status === 'APPROVED' || detailData.status === 'APPLIED' || detailData.status === 'RECOUNT_REQUIRED'" style="margin-top: 20px">
            <div style="font-weight: 600; margin-bottom: 8px; color: var(--cs-primary)">
              盘点差异预览
              <CompatText v-if="detailData.status === 'APPLIED'" type="success" style="font-size: 12px; margin-left: 8px">（盘点已完成）</CompatText>
              <CompatText v-else-if="detailData.status === 'RECOUNT_REQUIRED'" type="warning" style="font-size: 12px; margin-left: 8px">（已归档，只读追溯；不可应用）</CompatText>
              <CompatText v-else type="warning" style="font-size: 12px; margin-left: 8px">（已审批，应用差异后调整库存；零差异应用时库存不调整）</CompatText>
            </div>
            <CompatAlert
              v-if="diffLoadError"
              type="error"
              show-icon
              :closable="false"
              :title="diffLoadError"
            />
            <CompatTable :loading="diffLoading" :data="diffPreview" size="small" border>
              <CompatTableColumn label="批次/物料" min-width="220">
                <template #default="{ row }">
                  <div class="identity-primary">{{ row.batchNumber || row.materialBatchId }}</div>
                  <div class="identity-secondary">{{ row.materialName || '未命名物料' }}</div>
                </template>
              </CompatTableColumn>
              <CompatTableColumn label="系统库存" width="120" align="right">
                <template #default="{ row }">{{ row.systemQty }}{{ countDisplayUnit(row.quantityUnit) }}</template>
              </CompatTableColumn>
              <CompatTableColumn label="实盘数量" prop="actualQty" width="100" align="right">
                <template #default="{ row }">{{ row.actualQty != null ? `${row.actualQty}${countDisplayUnit(row.quantityUnit)}` : '—' }}</template>
              </CompatTableColumn>
              <CompatTableColumn label="差异" prop="differenceQty" width="90" align="right">
                <template #default="{ row }">
                  <span :style="{ color: Number(row.differenceQty) < 0 ? 'var(--cs-danger)' : Number(row.differenceQty) > 0 ? 'var(--cs-success)' : '' }">
                    {{ row.differenceQty != null ? `${Number(row.differenceQty) > 0 ? '+' : ''}${row.differenceQty}${countDisplayUnit(row.quantityUnit)}` : '—' }}
                  </span>
                </template>
              </CompatTableColumn>
              <CompatTableColumn label="类型" prop="differenceType" width="90">
                <template #default="{ row }">
                  <CompatTag v-if="row.differenceType === 'SURPLUS'" type="success" size="small">盘盈</CompatTag>
                  <CompatTag v-else-if="row.differenceType === 'SHORTAGE'" type="danger" size="small">盘亏</CompatTag>
                  <CompatTag v-else-if="row.differenceType === 'MATCH' || (row.differenceQty != null && Number(row.differenceQty) === 0)" type="info" size="small">账实一致</CompatTag>
                  <span v-else>—</span>
                </template>
              </CompatTableColumn>
            </CompatTable>
            <CompatEmpty
              v-if="!diffLoading && !diffLoadError && diffPreview.length === 0"
              description="无实际差异，无库存影响"
              :image-size="56"
            />
          </div>
        </div>
      </template>
      <template #footer>
        <CompatButton
          v-if="canCancelStocktake(detailData)"
          type="danger"
          :loading="cancelLoading"
          @click="openCancelDialog(detailData)"
        >取消盘点</CompatButton>
        <CompatButton @click="detailDialogVisible = false">关闭</CompatButton>
      </template>
    </CompatDialog>

    <!-- ──────────────── Count Entry Dialog ──────────────── -->
    <CompatDialog v-model="countDialogVisible" :title="`录入盘点数量 — ${countStocktakeNo}`" width="1040px">
      <CompatAlert
        type="info"
        show-icon
        :closable="false"
        title="盲盘：先数实物、填数量、点“提交”，提交后才显示账面数量和差异，且该行不可再改。按 Tab/Enter 跳到下一行。提交后仍为暂存，审批并应用后才完成。"
        style="margin-bottom: 16px"
      />
      <div class="count-toolbar">
        <CompatText class="count-status-text" :type="countUncounted > 0 ? 'warning' : 'success'">
          {{ countUncounted > 0 ? `尚有${countUncounted}行未提交` : '全部行已提交' }}
        </CompatText>
      </div>
      <CompatTable :loading="countLoading" :data="countItems" size="small" border>
        <CompatTableColumn label="批次号" min-width="190">
          <template #default="{ row }">
            <div class="identity-primary">{{ row.batchNo }}</div>
            <CompatTooltip :content="`内部ID：${row.batchId}`"><span class="identity-secondary">内部ID可悬停查看</span></CompatTooltip>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="物料名称" min-width="170">
          <template #default="{ row }">
            <div class="identity-primary">{{ row.materialName }}</div>
            <div class="identity-secondary">{{ row.materialCode }}</div>
          </template>
        </CompatTableColumn>
        <!-- 账面数量: 本行提交之后才露出来 (盲盘)。⛔ 不要改回直接读 row.systemQty -->
        <CompatTableColumn label="账面数量" width="120" align="right">
          <template #default="{ row }">
            <span v-if="revealedSystemQty(row) !== null">
              {{ revealedSystemQty(row) }}{{ countDisplayUnit(row.unit) }}
            </span>
            <span v-else style="color: var(--cs-muted)">提交后显示</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="实盘数量" width="190">
          <template #default="{ row, $index }">
            <div class="count-input-cell">
              <CompatInputNumber
                v-model="row.actualQty"
                :data-count-index="$index"
                :min="0"
                :precision="countIsFinishedGoods ? 2 : 6"
                size="small"
                style="width: 126px"
                placeholder="未盘点"
                :disabled="isRowLocked(row)"
                :aria-label="`${row.materialName} 实盘数量，单位${countDisplayUnit(row.unit)}`"
                @keydown.enter.prevent="focusNextCountInput($index)"
                @keydown.tab="handleCountTab($event, $index)"
              />
              <span class="unit-suffix">{{ countDisplayUnit(row.unit) }}</span>
            </div>
          </template>
        </CompatTableColumn>
        <!-- 差异: 取服务端算好的 differenceQty; 前端不再做 actualQty - systemQty -->
        <CompatTableColumn label="差异" width="110" align="right">
          <template #default="{ row }">
            <span v-if="revealedDifference(row) !== null">
              <span :style="{ color: Number(revealedDifference(row)) < 0 ? 'var(--cs-danger)' : Number(revealedDifference(row)) > 0 ? 'var(--cs-success)' : '' }">
                {{ Number(revealedDifference(row)) > 0 ? '+' : '' }}{{ revealedDifference(row) }}{{ countDisplayUnit(row.unit) }}
              </span>
            </span>
            <span v-else style="color: var(--cs-muted)">提交后显示</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="提交" width="120" align="center">
          <template #default="{ row }">
            <CompatTag v-if="isRowLocked(row)" type="success" size="small">已提交锁定</CompatTag>
            <CompatButton
              v-else
              size="small"
              type="primary"
              :loading="countSubmittingRowId === row.id"
              :disabled="row.actualQty == null"
              :aria-label="`提交 ${row.materialName} 的实盘数量`"
              @click="submitCountRow(row)"
            >提交</CompatButton>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="备注" min-width="150">
          <template #default="{ row }">
            <!-- 备注与实盘数一起提交, 所以锁定后同样不可改 -->
            <CompatInput v-model="row.notes" size="small" placeholder="可选备注" :disabled="isRowLocked(row)" />
          </template>
        </CompatTableColumn>
      </CompatTable>
      <!-- ── 副产价值确认 ── 只在本次盘点确实盘到副产批次时出现, 没有就整块不显示 -->
      <div v-if="byproductCredits.length > 0" class="byproduct-credit-section" data-testid="byproduct-credit-section">
        <div class="byproduct-credit-header">
          <span class="table-title">副产价值确认</span>
          <CompatText type="info" size="small">
            抵扣额 = 盘点重量 × 确认单价，由后端计算；未确认单价的副产不参与抵扣。
          </CompatText>
        </div>
        <CompatTable :loading="byproductLoading" :data="byproductCredits" size="small" border>
          <CompatTableColumn label="副产" min-width="170">
            <template #default="{ row }">
              <div class="identity-primary">{{ row.materialName || '（物料档案已删除）' }}</div>
              <div class="identity-secondary">{{ row.batchNumber }}</div>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="报工重量" width="120" align="right">
            <template #default="{ row }">
              <span v-if="row.reportedQuantity != null">
                {{ row.reportedQuantity }}{{ countDisplayUnit(row.unit) }}
              </span>
              <span v-else style="color: var(--cs-muted)">—</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="盘点重量（差异）" width="180" align="right">
            <template #default="{ row }">
              <span v-if="row.stocktakeQuantity != null">
                {{ row.stocktakeQuantity }}{{ countDisplayUnit(row.unit) }}
                <span v-if="row.differenceQuantity != null"
                      :style="{ color: row.differenceQuantity < 0 ? 'var(--cs-danger)' : row.differenceQuantity > 0 ? 'var(--cs-success)' : '' }">
                  （{{ row.differenceQuantity > 0 ? '+' : '' }}{{ row.differenceQuantity }}）
                </span>
              </span>
              <span v-else style="color: var(--cs-muted)">未盘点</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="确认单价" width="210">
            <template #default="{ row }">
              <div class="count-input-cell">
                <CompatInputNumber
                  v-model="row.draftUnitPrice"
                  :min="0"
                  :precision="4"
                  size="small"
                  style="width: 120px"
                  placeholder="未确认"
                  :aria-label="`${row.materialName || row.batchNumber} 副产单价`"
                />
                <CompatButton link type="primary" size="small" @click="confirmByproductPrice(row)">确认</CompatButton>
              </div>
              <div class="identity-secondary">当前：{{ formatCreditUnitPrice(row.unitPrice) }}</div>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="抵扣额" width="120" align="right">
            <template #default="{ row }">
              <span :style="{ color: row.credit == null ? 'var(--cs-muted)' : '' }">{{ formatCredit(row.credit) }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="状态" width="100" align="center">
            <template #default="{ row }">
              <CompatTag
                :type="creditStatus(row.unitPrice, row.priceConfirmedAt) === 'CONFIRMED' ? 'success' : 'info'"
                size="small"
              >
                {{ creditStatus(row.unitPrice, row.priceConfirmedAt) === 'CONFIRMED' ? '已确认' : '待确认' }}
              </CompatTag>
            </template>
          </CompatTableColumn>
        </CompatTable>
      </div>
      <template #footer>
        <!-- 逐行提交, 没有批量保存 —— 关闭只是关闭, 不会再落任何数据 -->
        <CompatButton type="primary" @click="closeCountDialog">关闭</CompatButton>
      </template>
    </CompatDialog>

    <!-- ──────────────── Approve Dialog ──────────────── -->
    <CompatDialog v-model="approveDialogVisible" title="审批盘点任务" width="760px">
      <template v-if="approveRow">
        <CompatDescriptions :column="2" border style="margin-bottom: 16px">
          <CompatDescriptionsItem label="盘点单号">{{ approveRow.stocktakeNo }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="仓库">{{ warehouseName(String(approveRow.warehouseId)) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="盘点基准">{{ formatBusinessDateTime(approveRow.inventoryCutoffAt || approveRow.initiatedAt) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="会计期间">{{ approveRow.periodMonth }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="执行开始">{{ formatBusinessDateTime(approveRow.countingStartedAt) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem :label="t('common.userDisplay.initiator')">{{ userDisplayName(approveRow.initiatedByDisplay) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="对账回溯" :span="2">
            {{ formatBusinessDateTime(approveRow.reconciliationStartAt) }} 至
            {{ formatBusinessDateTime(approveRow.reconciliationEndAt || approveRow.inventoryCutoffAt) }}
          </CompatDescriptionsItem>
        </CompatDescriptions>
        <CompatDescriptions :column="3" border style="margin-bottom: 16px">
          <CompatDescriptionsItem label="已盘/未盘">
            {{ approvalEvidence(approveRow).countedCount || 0 }} / {{ approvalEvidence(approveRow).uncountedCount || 0 }} 批
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="账实一致">{{ approvalEvidence(approveRow).matchCount || 0 }}批</CompatDescriptionsItem>
          <CompatDescriptionsItem label="盘盈/盘亏">
            {{ approvalEvidence(approveRow).surplusCount || 0 }} / {{ approvalEvidence(approveRow).shortageCount || 0 }} 批
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="盘盈数量">{{ formatGroupedQuantity(approvalEvidence(approveRow).surplusQuantityByUnit) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="盘亏数量">{{ formatGroupedQuantity(approvalEvidence(approveRow).shortageQuantityByUnit) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="库存影响">{{ approvalEvidence(approveRow).inventoryImpactMessage }}</CompatDescriptionsItem>
        </CompatDescriptions>
        <CompatTable
          v-if="approvalEvidence(approveRow).inventoryImpact"
          :data="(approveRow.items as TableRow[]) || []"
          size="small"
          border
          max-height="240"
          style="margin-bottom: 16px"
        >
          <CompatTableColumn label="影响批次/物料" min-width="230">
            <template #default="{ row }">
              <div class="identity-primary">{{ row.batchNumber || row.materialBatchId }}</div>
              <div class="identity-secondary">{{ row.materialName }}</div>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="系统→实盘" min-width="170">
            <template #default="{ row }">
              {{ row.systemQty }}{{ countDisplayUnit(row.quantityUnit) }} →
              {{ row.actualQty }}{{ countDisplayUnit(row.quantityUnit) }}
            </template>
          </CompatTableColumn>
        </CompatTable>
        <CompatForm label-width="80px">
          <CompatFormItem label="审批备注">
            <CompatInput v-model="approveNote" type="textarea" :rows="2" placeholder="可选" />
          </CompatFormItem>
        </CompatForm>
        <CompatAlert
          :type="approvalEvidence(approveRow).inventoryImpact ? 'warning' : 'success'"
          show-icon
          :closable="false"
          :title="approvalEvidence(approveRow).inventoryImpact
            ? '审批仅锁定复核结果；仍需执行“应用差异”后才会调整库存。'
            : '零差异审批后仍保留“确认应用（库存不调整）”步骤，用于最终锁定与审计。'"
        />
      </template>
      <template #footer>
        <CompatButton @click="approveDialogVisible = false">取消</CompatButton>
        <CompatButton type="success" :loading="approveLoading" @click="submitApprove">确认审批通过</CompatButton>
      </template>
    </CompatDialog>

    <!-- ──────────────── Reject Dialog ──────────────── -->
    <CompatDialog v-model="rejectDialogVisible" title="驳回盘点任务" width="480px">
      <template v-if="rejectRow">
        <CompatDescriptions :column="2" border style="margin-bottom: 16px">
          <CompatDescriptionsItem label="盘点单号">{{ rejectRow.stocktakeNo }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="仓库">{{ warehouseName(String(rejectRow.warehouseId)) }}</CompatDescriptionsItem>
        </CompatDescriptions>
        <CompatForm label-width="100px">
          <CompatFormItem label="驳回原因" required>
            <CompatSelect v-model="rejectReasonSelect" placeholder="选择驳回原因" style="width: 100%">
              <CompatOption v-for="opt in rejectReasonOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
            </CompatSelect>
          </CompatFormItem>
          <CompatFormItem v-if="rejectReasonSelect === 'OTHER'" label="补充说明" required>
            <CompatInput v-model="rejectReasonOther" type="textarea" :rows="2" placeholder="请填写具体原因" />
          </CompatFormItem>
        </CompatForm>
      </template>
      <template #footer>
        <CompatButton @click="rejectDialogVisible = false">取消</CompatButton>
        <CompatButton type="danger" :loading="rejectLoading" @click="submitReject">确认驳回</CompatButton>
      </template>
    </CompatDialog>

    <!-- ──────────────── Cancel Dialog ──────────────── -->
    <CompatDialog v-model="cancelDialogVisible" title="取消盘点任务" width="520px">
      <template v-if="cancelRow">
        <CompatDescriptions :column="2" border style="margin-bottom: 16px">
          <CompatDescriptionsItem label="盘点单号">{{ cancelRow.stocktakeNo || cancelRow.id }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="当前状态">{{ statusMap[String(cancelRow.status)]?.label || cancelRow.status }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="仓库" :span="2">{{ warehouseName(String(cancelRow.warehouseId)) }}</CompatDescriptionsItem>
        </CompatDescriptions>
        <CompatAlert
          type="warning"
          show-icon
          :closable="false"
          title="取消后将保留盘点记录和审计信息，库存不会发生变化。"
          style="margin-bottom: 16px"
        />
        <CompatForm label-width="100px">
          <CompatFormItem label="取消原因" required>
            <CompatSelect v-model="cancelReasonSelect" placeholder="请选择取消原因" style="width: 100%">
              <CompatOption v-for="option in cancelReasonOptions" :key="option.value" :label="option.label" :value="option.value" />
            </CompatSelect>
          </CompatFormItem>
          <CompatFormItem v-if="cancelReasonSelect === 'OTHER'" label="补充说明" required>
            <CompatInput v-model="cancelReasonOther" type="textarea" :rows="3" maxlength="500" show-word-limit placeholder="请填写具体取消原因" />
          </CompatFormItem>
        </CompatForm>
        <CompatAlert v-if="cancelError" type="error" show-icon :closable="false" :title="cancelError" />
      </template>
      <template #footer>
        <CompatButton @click="cancelDialogVisible = false">返回</CompatButton>
        <CompatButton type="danger" :loading="cancelLoading" @click="submitCancel">确认取消</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<style scoped>
.page-container {
  padding: 20px;
  background: var(--cs-bg);
  min-height: 100%;
}
.pending-defect-alert :deep([data-slot="wrapper"]) {
  flex: 1;
  min-width: 0;
  width: 100%;
}
.nowrap-cell {
  white-space: nowrap;
}
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.page-header h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: var(--cs-primary);
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.page-card {
  border-radius: 10px;
}
.detail-body {
  position: relative;
}
.dialog-loading {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 8px;
  color: var(--cs-muted);
}
.bulk-upload {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.bulk-file-input {
  display: none;
}
.bulk-file-name {
  font-size: 12px;
  color: var(--cs-ink);
}
.field-hint,
.identity-secondary {
  color: var(--cs-muted);
  font-size: 12px;
  line-height: 1.5;
}
.identity-primary {
  color: var(--cs-ink);
  font-weight: 600;
  overflow-wrap: anywhere;
}
.count-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.count-toolbar .count-status-text {
  margin-left: auto;
}
.count-input-cell {
  display: flex;
  align-items: center;
  gap: 6px;
}
.unit-suffix {
  color: var(--cs-ink);
  min-width: 24px;
}
.byproduct-credit-section {
  margin-top: 20px;
}
.byproduct-credit-header {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 8px;
}
.byproduct-credit-header .table-title {
  color: var(--cs-ink);
  font-weight: 600;
}
.bulk-confirm-trigger {
  display: inline-flex;
  border-radius: 4px;
  outline: none;
}
.bulk-confirm-trigger:focus-visible {
  outline: 2px solid var(--cs-primary);
  outline-offset: 2px;
}
.report-correction-warning {
  margin-bottom: 12px;
}
.report-correction-audit {
  margin-bottom: 16px;
}
</style>
