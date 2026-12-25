<script setup lang="ts">
import {
  CompatAlert,
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatIcon,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatRadio,
  CompatRadioGroup,
  CompatSelect,
  CompatSkeleton,
  CompatStep,
  CompatSteps,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  CompatTooltip,
} from '@/components/compat';
import { useT } from '@/i18n-pilot/useT';
import { userDisplayName } from '@/utils/userDisplayName';
import { ref, computed, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { useBusinessMode } from '@/composables/useBusinessMode';
import { get, post, put } from '@/api/request';
import { useFinanceFeedback } from '@/views/finance/financeFeedback';
import { formatAmount } from '@/utils/tableFormatters';
import { localizedUnit } from '@/utils/localizedUnit';
import { handleCatchError } from '@/utils/errorToast';
import NotFoundEmpty from '@/components/common/NotFoundEmpty.vue';
import DocumentTraceDrawer from '@/components/DocumentTraceDrawer.vue';
import WarehouseDeliveryPanel from './WarehouseDeliveryPanel.vue';
import { getTransferDocumentTrace } from '@/api/documentTrace';
import type { TableRow } from '@/types/api';
import { listWarehouses } from '@/api/factoryWarehouse';
import {
  aggregateTransferDemand,
  isTransferRowShortage,
  type TransferDetailItemRow,
} from './transferCreate';

const { t } = useT();
const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const { notify, confirmBox } = useFinanceFeedback();
const permissionStore = usePermissionStore();
const { label } = useBusinessMode();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('warehouse'));
const canViewPrice = computed(() => permissionStore.canViewPrice);
const transferId = computed(() => route.params.id as string);

const loading = ref(false);
const submitting = ref(false);
const transfer = ref<TableRow | null>(null);
const notFound = ref(false);
const notFoundMessage = ref('');

// 客户 2026-07-30: 单据上看不到上下游、也没有「返回原单」——「严重影响工作效率」
// 调拨单的「原单」= internal_transfers.production_plan_id 指向的生产计划 (手工调拨没有, 属正常)
const documentTraceVisible = ref(false);
function loadDocumentTrace() {
  const fid = factoryId.value;
  // 禁止降级: 没有工厂上下文就明确报错, 不用空串去调接口拿一个看不懂的 400
  if (!fid) return Promise.reject(new Error('当前账号未绑定工厂，无法查询单据追踪'));
  return getTransferDocumentTrace(fid, transferId.value);
}

// 取消原因；审批通过/驳回只允许在统一 OA 审批中心处理。
const TRANSFER_REJECT_REASONS = [
  { value: '库存不足', label: '库存不足' },
  { value: '计划取消', label: '计划取消' },
  { value: '重复调拨', label: '重复调拨' },
  { value: '信息有误', label: '信息有误' },
  { value: '_other', label: '其他原因' },
];
const reasonDialogVisible = ref(false);
const reasonDialogAction = ref('cancel');
const reasonSelect = ref('');
const reasonOtherText = ref('');

const statusMap: Record<string, { text: string; type: string }> = {
  DRAFT: { text: '草稿', type: 'info' },
  REQUESTED: { text: '已申请', type: 'warning' },
  APPROVED: { text: '已批准', type: '' },
  REJECTED: { text: '已驳回', type: 'danger' },
  SHIPPED: { text: '已发运', type: 'warning' },
  RECEIVED: { text: '已签收', type: '' },
  CONFIRMED: { text: '已确认', type: 'success' },
  CANCELLED: { text: '已取消', type: 'info' },
};

// Bug fix (fool-proof-design audit): 原三元链 `A ? x : B ? y : z` 把非 HQ_TO_BRANCH/BRANCH_TO_BRANCH
// 的类型 (含 WAREHOUSE_TO_WAREHOUSE 仓库间调拨) 全部误判为 '分部→总部'. 改用完整 map, 与
// transfer/list.vue 的 typeMap 保持一致 (含 WAREHOUSE_TO_WAREHOUSE 真实标签).
const TRANSFER_TYPE_LABELS: Record<string, string> = {
  HQ_TO_BRANCH: '总部→分部',
  BRANCH_TO_BRANCH: '分部→分部',
  BRANCH_TO_HQ: '分部→总部',
  WAREHOUSE_TO_WAREHOUSE: '仓库间调拨',
};
function transferTypeLabel(type?: string | null): string {
  if (!type) return '-';
  return TRANSFER_TYPE_LABELS[type] || type;
}

// 状态流转步骤
const statusSteps = ['DRAFT', 'REQUESTED', 'APPROVED', 'SHIPPED', 'RECEIVED', 'CONFIRMED'];
const intraFactoryStatusSteps = ['DRAFT', 'REQUESTED', 'APPROVED', 'CONFIRMED'];
const terminalStatuses = ['REJECTED', 'CANCELLED'];

// 仓库真名解析 (Rule 2 防呆: 富确认弹窗要显示 源仓→目标仓, 不是裸 UUID), 同
// material-requisitions/list.vue 的 warehouseNameMap 写法.
const warehouseNameMap = ref<Record<string, string>>({});
async function loadWarehouseNames() {
  if (!factoryId.value) return;
  try {
    const res = await listWarehouses(factoryId.value);
    if (res.success) {
      const map: Record<string, string> = {};
      (res.data || []).forEach((w) => { map[w.id] = w.name; });
      warehouseNameMap.value = map;
    }
  } catch {
    // best-effort: 展示回退到裸 ID, 不阻塞主流程
  }
}
function warehouseName(id?: string | null): string {
  if (!id) return '-';
  return warehouseNameMap.value[id] || id;
}

onMounted(() => {
  loadTransfer();
  loadWarehouseNames();
});

async function loadTransfer() {
  if (!factoryId.value || !transferId.value) return;
  loading.value = true;
  try {
    const res = await get(`/${factoryId.value}/transfers/${transferId.value}`);
    if (res.success) {
      transfer.value = res.data;
      // 签收后加载差异单（RECEIVED / CONFIRMED）
      if (res.data?.status === 'RECEIVED' || res.data?.status === 'CONFIRMED') {
        loadDiffs();
      }
    }
  } catch (err: any) {
    // axios interceptor wraps as ApiError(message, code, status)
    const status = err?.status ?? err?.response?.status;
    const code = err?.code ?? err?.response?.data?.code;
    if (status === 404 || status === 403 || code === 'NOT_FOUND' || code === 'FORBIDDEN') {
      notFound.value = true;
      notFoundMessage.value = err?.message || err?.response?.data?.message || '记录不存在';
    }
    // axios interceptor shows toast already (Bug #319 fix), component doesn't add fallback
  }
  finally { loading.value = false; }
}

function currentStep() {
  if (!transfer.value) return 0;
  if (terminalStatuses.includes(transfer.value.status)) return -1;
  const steps = isIntraFactory.value ? intraFactoryStatusSteps : statusSteps;
  const idx = steps.indexOf(transfer.value.status);
  return idx >= 0 ? idx : 0;
}

const stepsStatus = computed(() => {
  if (!transfer.value) return 'process';
  return terminalStatuses.includes(transfer.value.status) ? 'error' : 'process';
});

const isOutbound = computed(() => transfer.value?.sourceFactoryId === factoryId.value);
const isIntraFactory = computed(() => Boolean(
  transfer.value?.sourceFactoryId
    && transfer.value.sourceFactoryId === transfer.value.targetFactoryId,
));
// Bug fix (module-verify 2026-07-03): 同厂(仓间, 如原料仓→生产仓)调拨 sourceFactoryId===targetFactoryId,
// isOutbound 恒为 true → 之前 receive/confirm 按钮门控在 `!isOutbound` 上, 永不渲染, 调拨单卡死在 SHIPPED。
// 后端 assertSourceFactory/assertTargetFactory 对同厂调拨两个都放行(factoryId 同时等于 source 和 target),
// 所以门控只需加 isInbound: 同厂时 isOutbound 和 isInbound 都为 true, 发运+签收/入库按钮都渲染。
const isInbound = computed(() => transfer.value?.targetFactoryId === factoryId.value);

// Rule 2 (fool-proof-design): 富确认弹窗 — 品名 × 数量, 供 handleAction 各操作复用
// (对齐 material-requisitions/list.vue 的 buildItemsSummaryHtml 写法)。
// Bug fix (residual UX re-verify 2026-07): GET /{factoryId}/transfers/{id} 返回的
// item 里 materialType/productType 并未 hydrate (nested 对象缺失), 但后端确实回填了
// 扁平字段 row.itemName (人类可读品名, 如 "牛肉前腱子")。原逻辑只 fallback 到
// materialTypeId/productTypeId (裸编码 RMT_xxx), 从未检查 row.itemName → 表格和确认弹窗
// 都显示裸编码。row.itemName 优先于裸 id fallback (但仍让已 hydrate 的 materialType/productType
// 优先, 因为那是更结构化的来源)。
function transferItemName(row: Record<string, unknown>): string {
  const mt = row.materialType as { name?: string } | undefined;
  const pt = row.productType as { name?: string } | undefined;
  return String(
    mt?.name || pt?.name || row.itemName || row.materialTypeId || row.productTypeId || '-',
  );
}
function buildTransferItemsSummaryHtml(): string {
  const items = (transfer.value?.items as Record<string, unknown>[] | undefined) || [];
  if (items.length === 0) return '<div style="color:var(--cs-muted)">（无物料明细）</div>';
  const rows = items
    .map((it) => `<div>${transferItemName(it)} × ${it.quantity ?? 0}${localizedUnit(it.unit)}</div>`)
    .join('');
  return `<div style="margin-top:8px;max-height:200px;overflow-y:auto">${rows}</div>`;
}

async function handleAction(action: string) {
  if (submitting.value) return;
  if (action === 'cancel') {
    reasonDialogAction.value = action;
    reasonSelect.value = '';
    reasonOtherText.value = '';
    reasonDialogVisible.value = true;
    return;
  }
  const map: Record<string, { label: string; url: string }> = {
    request: { label: '提交 OA 审批', url: `/${factoryId.value}/transfers/${transferId.value}/request` },
    ship: { label: '确认发运', url: `/${factoryId.value}/transfers/${transferId.value}/ship` },
    receive: { label: '确认签收', url: `/${factoryId.value}/transfers/${transferId.value}/receive` },
    confirm: { label: '确认入库', url: `/${factoryId.value}/transfers/${transferId.value}/confirm` },
  };
  const a = map[action];
  if (!a) return;
  // Rule 2 防呆修复: 原弹窗 `确认${a.label}？` + 标题 '操作确认' 在 a.label 本身含"确认"时
  // (如"确认签收") 拼出 "确认确认签收？" 的重复错字; 且完全没有单号/物料/仓库上下文,
  // 低技术素养仓管员点一下就签收, 无从核对。改为对齐 material-requisitions 的富确认样式:
  // 标题直接用 a.label (自身已是完整短语, 不再前缀"确认"), 正文带 单号 + 仓库路由 + 物料清单。
  const t = transfer.value;
  const routeLine = (t?.sourceWarehouseId || t?.targetWarehouseId)
    ? `<div style="margin-top:4px">${warehouseName(t?.sourceWarehouseId)} → ${warehouseName(t?.targetWarehouseId)}</div>`
    : '';
  try {
    await confirmBox(
      `<div>调拨单号：<b>${t?.transferNumber || ''}</b></div>` +
        routeLine +
        buildTransferItemsSummaryHtml(),
      a.label,
      { type: 'warning', dangerouslyUseHTMLString: true, confirmButtonText: a.label, cancelButtonText: '取消' },
    );
  } catch { return; }
  submitting.value = true;
  try {
    const res = await post(a.url);
    if (res.success) { notify.success(`${a.label}成功`); loadTransfer(); }
    else { notify.error(res.message || `${a.label}失败，请重试`); }
  } catch (e) { handleCatchError(e, `${a.label}失败，请检查网络`); }
  finally { submitting.value = false; }
}

// 取消调拨需记录原因；审批拒绝在 OA 审批中心完成。
async function submitReasonAction() {
  if (!reasonSelect.value) {
    notify.warning('请选择原因');
    return;
  }
  if (reasonSelect.value === '_other' && !reasonOtherText.value.trim()) {
    notify.warning('请填写具体原因');
    return;
  }
  const reason =
    reasonSelect.value === '_other' ? reasonOtherText.value.trim() : reasonSelect.value;
  const action = 'cancel';
  const actionLabel = '取消';
  // 后端 cancel 用 @RequestParam reason (query 参数), 非 body → 拼进 URL
  const url = `/${factoryId.value}/transfers/${transferId.value}/${action}?reason=${encodeURIComponent(reason)}`;
  reasonDialogVisible.value = false;
  submitting.value = true;
  try {
    const res = await post(url, {});
    if (res.success) { notify.success(`${actionLabel}成功`); loadTransfer(); }
    else { notify.error({ message: res.message || `${actionLabel}失败，请重试`, duration: 0, showClose: true }); }
  } catch (e) { handleCatchError(e, `${actionLabel}失败，请检查网络`); }
  finally { submitting.value = false; }
}

function goToOaProgress() {
  router.push({ path: '/workflow/my-created', query: { moduleCode: 'INVENTORY_TRANSFER' } });
}

// PR #289 §B4 — display source-warehouse current stock per transfer item.
// Backend returns `currentStock` populated on each item via TransferServiceImpl.populateCurrentStock.
function formatStock(v: unknown): string {
  if (v === null || v === undefined || v === '') return '-';
  const n = typeof v === 'number' ? v : Number(v);
  if (Number.isNaN(n)) return '-';
  return n.toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

/**
 * 本单对每个物料的<b>合计</b>需求 —— 逐行比库存对"同一物料写成多行"完全沉默。
 *
 * <p>2026-08-09 六膳门 TRF-20260809-1790: 「金蒜牛排调味料 滚揉用」两行各 1000kg, 主仓只有
 * 1000kg。currentStock 是<b>按物料</b>查的实时可用量, 两行都返回 1,000 —— 逐行比 1000 ≤ 1000
 * 都不标红, 确认按钮照常可点; 但两行扣的是同一批库存, 后端第二行必然扣不到。
 * 建单侧已禁止重复行, 这里承接的是禁令之前落库的存量单据。
 */
const demandByIdentity = computed(() => aggregateTransferDemand(
  (transfer.value?.items as TransferDetailItemRow[] | undefined) ?? []));

function isStockShortage(row: Record<string, unknown>): boolean {
  return isTransferRowShortage(row as TransferDetailItemRow, demandByIdentity.value);
}

// Issue #744: 调拨单缺库存预检 — 任何一行库存不足时,禁用「确认发运」按钮 (调出方视角).
// 列表表头展示 "现有库存" 红色高亮 (already wired in this file via .stock-shortage class).
const hasStockShortage = computed(() => {
  if (!transfer.value?.items?.length) return false;
  return (transfer.value.items as Record<string, unknown>[]).some(isStockShortage);
});

const shipBlockedReason = computed(() => {
  if (!hasStockShortage.value) return '';
  const shortageRows = (transfer.value?.items as Record<string, unknown>[] | undefined)
    ?.filter(isStockShortage) ?? [];
  // 重复行会让同一物料出现两次, 名字去重 —— 报"缺 A, A"读起来像两种东西各缺一份。
  const names = [...new Set(shortageRows.map(r => transferItemName(r)))];
  const duplicated = shortageRows.length > names.length;
  return `库存不足 (${names.join(', ')}).`
    + (duplicated ? ' 该物料在本单里写了多行, 多行会各自去扣同一批库存 —— 请取消本单, 合并成一行后重建.' : '')
    + ' 请先采购或调入补足后再发货.';
});

// ==================== B1 两阶段批次选择 (PR #309 B1=C, 2026-05-11) ====================
// SHIP 前 (status=APPROVED), 调出方用户可为每个 item 预选批次:
//   - 留空 = 默认 FEFO (最早过期先扣)
//   - 选具体批次 = 优先扣减该批次, 不足部分 FEFO 兜底

interface BatchOption {
  batchId: string;
  batchNumber: string;
  availableQuantity: number;
  // fool-proof-design Rule 1 (预先显示边界, 2026-07-05): 「货架实物」= availableQuantity −
  // 未小结报工消耗 (backend TransferServiceImpl#getAvailableBatchesForItem 只对
  // RAW_MATERIAL/PACKAGING_MATERIAL 批次算; 无待扣时后端可能不带此字段 或 与 availableQuantity
  // 相等 — honest-null: 缺失/相等时不额外提示, 避免噪音)。⛔ 纯展示, 不改任何 :max/gate。
  physicalAvailable?: number | null;
  expireDate: string | null;
  warehouseId: string;
}

const availableBatchesMap = ref<Record<string, BatchOption[]>>({}); // itemId → 可用批次列表
const batchesLoading = ref<Record<string, boolean>>({});

// 仅 APPROVED 状态 + 调出方角度才显示批次列
const canSelectBatch = computed(() =>
  transfer.value?.status === 'APPROVED' && isOutbound.value && canWrite.value,
);

async function loadAvailableBatches(itemId: string | number) {
  if (!factoryId.value || !transferId.value || itemId === null || itemId === undefined) return;
  const key = String(itemId);
  batchesLoading.value[key] = true;
  try {
    const res = await get<BatchOption[]>(
      `/${factoryId.value}/transfers/${transferId.value}/items/${itemId}/available-batches`,
    );
    if (res.success) availableBatchesMap.value[key] = res.data || [];
  } catch (e) { handleCatchError(e, '加载可用批次失败'); }
  finally { batchesLoading.value[key] = false; }
}

async function onBatchChange(itemId: string | number, sourceBatchId: string | null) {
  if (!factoryId.value || !transferId.value) return;
  try {
    const res = await put(
      `/${factoryId.value}/transfers/${transferId.value}/items/${itemId}/source-batch`,
      { sourceBatchId },
    );
    if (res.success) {
      notify.success(sourceBatchId ? '已锁定批次' : '已切换为默认 FEFO');
      loadTransfer(); // refresh to show updated sourceBatchId
    } else {
      notify.error(res.message || '批次保存失败');
    }
  } catch (e) { handleCatchError(e, '批次保存失败, 请重试'); }
}

async function updateItemQuantity(itemId: string | number, quantity: unknown) {
  const normalizedQuantity = Number(quantity);
  if (!factoryId.value || !transferId.value || !Number.isFinite(normalizedQuantity) || normalizedQuantity <= 0) return;
  try {
    const res = await put(
      `/${factoryId.value}/transfers/${transferId.value}/items/${itemId}/quantity`,
      { quantity: normalizedQuantity },
    );
    if (res.success) {
      notify.success('调拨数量已保存');
      await loadTransfer();
    } else {
      notify.error(res.message || '调拨数量保存失败');
    }
  } catch (e) { handleCatchError(e, '调拨数量保存失败'); }
}

function formatBatchLabel(b: BatchOption): string {
  const parts = [b.batchNumber, `可用 ${formatStock(b.availableQuantity)}`];
  // fool-proof-design Rule 1 (预先显示边界): 只在货架实物 < 可用量 (即有未小结生产占用) 时才附加提示,
  // 让调出方在选批次时就知道真实可搬动量 — 与批次占用数量的 :max gate 无关, 纯提示。
  if (
    b.physicalAvailable != null &&
    Number(b.physicalAvailable) < Number(b.availableQuantity)
  ) {
    parts.push(`货架实物 ${formatStock(b.physicalAvailable)}`);
  }
  if (b.expireDate) parts.push(`到期 ${b.expireDate}`);
  return parts.join(' · ');
}

// ==================== 调拨差异找单（TDIFF）====================

interface DiffRecord {
  id: string;
  diffNumber: string;
  itemName: string | null;
  shippedQuantity: number;
  receivedQuantity: number;
  diffQuantity: number;
  unit: string | null;
  status: string;
  decision: string | null;
  decisionAt: string | null;
  decisionNotes: string | null;
}

const diffs = ref<DiffRecord[]>([]);
const diffsLoading = ref(false);
const decideDialogVisible = ref(false);
const decidingDiff = ref<DiffRecord | null>(null);
const decideForm = ref({ decision: '', notes: '' });
const decideSubmitting = ref(false);

const diffStatusMap: Record<string, { text: string; type: string }> = {
  PENDING: { text: '待处理', type: 'warning' },
  RESOLVED: { text: '已处理', type: 'success' },
};

const diffDecisionMap: Record<string, string> = {
  FOUND_BACK: '找回货物',
  WRITE_OFF_LOSS: '核销损耗',
  TRANSFER_DAMAGE: '转报损',
};

async function loadDiffs() {
  if (!factoryId.value || !transferId.value) return;
  diffsLoading.value = true;
  try {
    const res = await get<DiffRecord[]>(
      `/${factoryId.value}/transfer-diffs/by-transfer/${transferId.value}`,
    );
    if (res.success) diffs.value = res.data || [];
  } catch {
    // 非核心：静默失败，不影响主界面
  } finally {
    diffsLoading.value = false;
  }
}

function openDecideDialog(diff: DiffRecord) {
  decidingDiff.value = diff;
  decideForm.value = { decision: '', notes: '' };
  decideDialogVisible.value = true;
}

async function submitDecide() {
  if (!decidingDiff.value || !decideForm.value.decision) {
    notify.error('请选择处理方式');
    return;
  }
  decideSubmitting.value = true;
  try {
    const res = await post(
      `/${factoryId.value}/transfer-diffs/${decidingDiff.value.id}/decide`,
      { decision: decideForm.value.decision, notes: decideForm.value.notes || null },
    );
    if (res.success) {
      notify.success('差异单已处理');
      decideDialogVisible.value = false;
      loadDiffs();
    } else {
      notify.error({ message: res.message || '操作失败', duration: 0, showClose: true });
    }
  } catch (e) { handleCatchError(e, '提交失败，请检查网络'); }
  finally { decideSubmitting.value = false; }
}

// watch 备用：handleAction('receive') 后 loadTransfer 刷新会触发 loadDiffs（在 loadTransfer 内已处理）
</script>

<template>
  <NotFoundEmpty v-if="notFound"
    :description="notFoundMessage"
    return-path="/transfer/list" />
  <div v-else class="page-wrapper">
    <CompatSkeleton v-if="loading && !transfer" :rows="6" animated />
    <UCard class="page-card">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <CompatButton data-activity-action="transfer.detail.back" icon="i-lucide-arrow-left" @click="router.push('/transfer/list')">返回</CompatButton>
            <span class="page-title">{{ label('transfer') }}详情</span>
            <CompatButton v-if="transfer" data-activity-action="transfer.trace.open" plain @click="documentTraceVisible = true">单据追溯</CompatButton>
            <CompatTag v-if="transfer" :type="(statusMap[transfer.status]?.type) || 'info'" size="large">
              {{ statusMap[transfer.status]?.text || transfer.status }}
            </CompatTag>
          </div>
          <div class="header-right" v-if="transfer && canWrite">
            <CompatButton v-if="transfer.status === 'DRAFT'" data-activity-action="transfer.approval.submit" type="warning" :loading="submitting" @click="handleAction('request')">提交 OA 审批</CompatButton>
            <CompatButton v-if="transfer.status === 'REQUESTED'" data-activity-action="transfer.approval.view" type="primary" plain @click="goToOaProgress">查看审批进度</CompatButton>
            <!-- 同厂仓间调拨此前被 `!isIntraFactory` 排除在这道闸之外, 落到下面的 v-else-if
                 分支 → 库存不足也照常可点「确认调拨入库」, 直到后端 409 才知道 (2026-08-09
                 六膳门 TRF-20260809-1790 走的正是这条路)。同厂/跨厂共用同一道闸, 只换按钮文案。 -->
            <CompatTooltip
              v-if="transfer.status === 'APPROVED' && isOutbound && hasStockShortage"
              :content="shipBlockedReason" placement="top">
              <span>
                <CompatButton data-activity-action="transfer.stock.blocked" type="primary" disabled>{{ isIntraFactory ? '确认调拨入库' : '确认发运' }}</CompatButton>
              </span>
            </CompatTooltip>
            <CompatButton
              v-else-if="transfer.status === 'APPROVED' && isIntraFactory"
              data-activity-action="transfer.inbound.confirm"
              type="success"
              :loading="submitting"
              @click="handleAction('confirm')">确认调拨入库</CompatButton>
            <CompatButton
              v-else-if="transfer.status === 'APPROVED' && isOutbound"
              data-activity-action="transfer.ship.confirm"
              type="primary"
              :loading="submitting"
              @click="handleAction('ship')">确认发运</CompatButton>
            <CompatButton v-if="transfer.status === 'SHIPPED' && isInbound && !isIntraFactory" data-activity-action="transfer.receive.confirm" type="primary" :loading="submitting" @click="handleAction('receive')">确认签收</CompatButton>
            <CompatButton v-if="transfer.status === 'RECEIVED' && isInbound && !isIntraFactory" data-activity-action="transfer.inbound.confirm" type="success" :loading="submitting" @click="handleAction('confirm')">确认入库</CompatButton>
            <CompatButton v-if="['DRAFT','REQUESTED'].includes(transfer.status)" data-activity-action="transfer.cancel" :disabled="submitting" @click="handleAction('cancel')">取消</CompatButton>
          </div>
        </div>
      </template>

      <template v-if="transfer">
        <WarehouseDeliveryPanel :transfer-id="transferId" :status="transfer.status" :can-write="canWrite" @changed="loadTransfer" />
        <!-- 状态流程 -->
        <CompatSteps v-if="!terminalStatuses.includes(transfer.status)" :active="currentStep()" finish-status="success" style="margin-bottom: 24px">
          <CompatStep title="草稿" />
          <CompatStep title="已申请" />
          <CompatStep title="已批准" />
          <CompatStep v-if="!isIntraFactory" title="已发运" />
          <CompatStep v-if="!isIntraFactory" title="已签收" />
          <CompatStep title="已确认" />
        </CompatSteps>
        <CompatAlert v-else :title="`该调拨单已${statusMap[transfer.status]?.text}`" :type="transfer.status === 'REJECTED' ? 'error' : 'info'" show-icon :closable="false" style="margin-bottom: 24px" />
        <CompatAlert
          v-if="transfer.status === 'REQUESTED'"
          type="warning"
          show-icon
          :closable="false"
          style="margin-bottom: 16px"
          title="该调拨单正在统一 OA 审批"
          description="业务详情页仅展示审批进度；通过、驳回等审批动作请由有权人员在个人 OA 中处理。" />

        <!-- 客户 2026-07-30 反馈「审核后 库存没有过来」: 审批通过 ≠ 库存过账, 同厂调拨还要点一次
             「确认调拨入库」才扣源仓/建目标仓批次。而审批是在个人 OA 里做的, 批完人不在本页,
             没有任何地方告诉他还差一步 —— 实测客户 3 张单卡在 APPROVED, 最早一张卡了 6 周。
             防呆 Rule 5 (dead-end 改导航): 明说"还没到账 + 下一步点哪个按钮"。

             仓库 id 为空时说「未指定仓库」，不摆「调出仓/调入仓」这种不存在的名字
             （全库没有仓库叫这两个名，2026-08-02 六膳门 prod 实测）。
             HQ_TO_BRANCH 等跨工厂类型的仓库字段本就允许为空，是合法状态，如实说即可。
             warehouseName 自身查不到时回落到 id，已是诚实回落，这里只补 id 为空那一档。 -->
        <CompatAlert
          v-if="transfer.status === 'APPROVED' && isIntraFactory"
          type="warning" show-icon :closable="false" style="margin-bottom: 16px"
          title="审批已通过，但库存还没过账 —— 还差最后一步"
          :description="`点右上角「确认调拨入库」后，${warehouseName(transfer.sourceWarehouseId) || '未指定仓库'} 才会扣减、${warehouseName(transfer.targetWarehouseId) || '未指定仓库'} 才会收到货。在此之前两边库存都不变。`" />

        <!-- Issue #744: 库存不足时主动告警 (调出方视角) -->
        <CompatAlert
          v-if="transfer.status === 'APPROVED' && isOutbound && hasStockShortage"
          type="error" show-icon :closable="false" style="margin-bottom: 16px"
          title="原料库存不足，无法发货"
          :description="shipBlockedReason" />

        <CompatDescriptions :column="3" border>
          <CompatDescriptionsItem label="调拨编号">{{ transfer.transferNumber }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="调拨类型">
            {{ transferTypeLabel(transfer.transferType) }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem v-if="canViewPrice" label="总金额">{{ formatAmount(transfer.totalAmount) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="调出方">{{ transfer.sourceFactory?.name || transfer.sourceFactoryId }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="调入方">{{ transfer.targetFactory?.name || transfer.targetFactoryId }}</CompatDescriptionsItem>
          <!-- Rule 2 (fool-proof-design): 同厂仓库间调拨 (WAREHOUSE_TO_WAREHOUSE) 只看调出方/调入方
               (同一工厂) 分不清究竟哪个仓到哪个仓, 加仓库名. -->
          <CompatDescriptionsItem v-if="transfer.sourceWarehouseId || transfer.targetWarehouseId" label="仓库路由">
            {{ warehouseName(transfer.sourceWarehouseId) }} → {{ warehouseName(transfer.targetWarehouseId) }}
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="调拨日期">{{ transfer.transferDate }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="预计到达">{{ transfer.expectedArrivalDate || '-' }}</CompatDescriptionsItem>
          <!-- fool-proof-design Rule 2: 后端 getTransferById 已解析 requestedByName/approvedByName (userId→姓名). -->
          <CompatDescriptionsItem :label="t('common.userDisplay.requester')">{{ userDisplayName(transfer.requestedByName) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem :label="t('common.userDisplay.approver')">{{ transfer.approvedBy == null && !transfer.approvedByName ? '-' : userDisplayName(transfer.approvedByName) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="备注" :span="3">{{ transfer.remark || '-' }}</CompatDescriptionsItem>
        </CompatDescriptions>

        <h3 style="margin: 20px 0 12px">调拨明细</h3>
        <CompatTable :data="transfer.items || []" border stripe empty-text="暂无明细数据">
          <CompatTableColumn label="类型" width="100" align="center">
            <template #default="{ row }">
              <CompatTag :type="row.itemType === 'RAW_MATERIAL' ? '' : 'success'" size="small">
                {{ row.itemType === 'RAW_MATERIAL' ? '原料' : '成品' }}
              </CompatTag>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="品名" min-width="150">
            <template #default="{ row }">
              {{ transferItemName(row) }}
            </template>
          </CompatTableColumn>
          <!-- 客户 2026-08-09 反馈: 数量列全是裸数字, 单位孤零零挂在三列之外的「单位」列 ——
               看「1000 / 1,000 / 0」要横跨半个表格才知道是 kg 还是箱。新建表单一直是
               「300 kg」这样自带单位的 (list.vue 现有库存列), 详情页反而不是。
               改法: 每个数量各自带单位, 删掉那个只用来配单位的独立列 (它现在纯属重复)。 -->
          <CompatTableColumn label="调拨数量" width="170" align="right">
            <template #default="{ row }">
              <CompatInputNumber
                v-if="transfer.status === 'DRAFT' && isOutbound && canWrite"
                :model-value="Number(row.quantity)"
                :min="0.0001"
                :precision="4"
                controls-position="right"
                size="small"
                @change="(quantity: number | undefined) => updateItemQuantity(row.id, quantity)" />
              <span v-else>{{ row.quantity }}</span>
              <span class="unit-suffix">{{ localizedUnit(row.unit) }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="现有库存" width="150" align="right">
            <template #header>
              <CompatTooltip content="调出方当前可用库存 (实时查询)" placement="top">
                <span>现有库存 <CompatIcon icon="i-lucide-info" style="vertical-align: -2px" /></span>
              </CompatTooltip>
            </template>
            <template #default="{ row }">
              <span :class="{ 'stock-shortage': isStockShortage(row) }">
                {{ formatStock(row.currentStock) }}
              </span>
              <span class="unit-suffix">{{ localizedUnit(row.unit) }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="已收数量" width="140" align="right">
            <template #default="{ row }">
              {{ row.receivedQuantity || 0 }}<span class="unit-suffix">{{ localizedUnit(row.unit) }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn v-if="canViewPrice" prop="unitPrice" label="单价" width="120" align="right">
            <template #default="{ row }">{{ formatAmount(row.unitPrice) }}</template>
          </CompatTableColumn>
          <CompatTableColumn v-if="canViewPrice" label="小计" width="130" align="right">
            <template #default="{ row }">{{ formatAmount(row.quantity * row.unitPrice) }}</template>
          </CompatTableColumn>
          <!-- B1: SHIP 前批次选择 (status=APPROVED + 调出方视角) -->
          <CompatTableColumn v-if="canSelectBatch" label="发货批次" width="280" align="left">
            <template #header>
              <CompatTooltip
                content="留空 = 默认按 FEFO (最早过期) 扣减; 选具体批次 = 优先扣该批次. 卤味业务建议选新货."
                placement="top">
                <span>发货批次 <CompatIcon icon="i-lucide-info" style="vertical-align: -2px" /></span>
              </CompatTooltip>
            </template>
            <template #default="{ row }">
              <CompatSelect
                :model-value="row.sourceBatchId || ''"
                placeholder="默认 FEFO (自动选最早过期)"
                clearable
                size="small"
                style="width: 100%"
                :loading="batchesLoading[String(row.id)]"
                @visible-change="(v: boolean) => v && !availableBatchesMap[String(row.id)] && loadAvailableBatches(row.id)"
                @change="(v: string | null) => onBatchChange(row.id, v || null)">
                <CompatOption label="默认 FEFO (自动选最早过期)" value="" />
                <CompatOption
                  v-for="b in availableBatchesMap[String(row.id)] || []"
                  :key="b.batchId"
                  :label="formatBatchLabel(b)"
                  :value="b.batchId" />
              </CompatSelect>
            </template>
          </CompatTableColumn>
        </CompatTable>

        <!-- ════ 调拨差异找单（签收后自动出现） ════ -->
        <template v-if="['RECEIVED','CONFIRMED'].includes(transfer.status)">
          <div style="display:flex; align-items:center; gap:8px; margin: 28px 0 12px">
            <h3 style="margin:0">调拨差异找单</h3>
            <CompatTag v-if="diffs.filter(d => d.status === 'PENDING').length > 0" type="danger" size="small">
              {{ diffs.filter(d => d.status === 'PENDING').length }} 条待处理
            </CompatTag>
            <CompatTag v-else-if="diffs.length > 0" type="success" size="small">全部已处理</CompatTag>
            <CompatTag v-else type="info" size="small">无差异</CompatTag>
            <CompatButton size="small" :loading="diffsLoading" @click="loadDiffs()">刷新</CompatButton>
          </div>

          <CompatAlert
            v-if="diffs.filter(d => d.status === 'PENDING').length > 0"
            type="warning" show-icon :closable="false" style="margin-bottom: 12px"
            title="存在未处理的调拨差异"
            description="发出量与实收量不符，请核实差异原因后选择处理方式（找回 / 核销损耗 / 转报损）" />

          <CompatTable :loading="diffsLoading" :data="diffs" border stripe empty-text="签收量与发货量一致，无差异">
            <CompatTableColumn prop="diffNumber" label="差异单号" width="220" />
            <CompatTableColumn label="品名" min-width="140">
              <template #default="{ row }">{{ row.itemName || '-' }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="发货量" width="110" align="right">
              <template #default="{ row }">{{ row.shippedQuantity }} {{ localizedUnit(row.unit) }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="实收量" width="110" align="right">
              <template #default="{ row }">{{ row.receivedQuantity }} {{ localizedUnit(row.unit) }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="差异量" width="110" align="right">
              <template #default="{ row }">
                <span class="diff-qty">-{{ row.diffQuantity }} {{ localizedUnit(row.unit) }}</span>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="状态" width="100" align="center">
              <template #default="{ row }">
                <CompatTag :type="(diffStatusMap[row.status]?.type) || 'info'" size="small">
                  {{ diffStatusMap[row.status]?.text || row.status }}
                </CompatTag>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="处理结果" min-width="120">
              <template #default="{ row }">
                <span v-if="row.decision">{{ diffDecisionMap[row.decision] || row.decision }}</span>
                <span v-else class="text-muted">未处理</span>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="备注" min-width="140">
              <template #default="{ row }">{{ row.decisionNotes || '-' }}</template>
            </CompatTableColumn>
            <CompatTableColumn v-if="canWrite" label="操作" width="100" align="center" fixed="right">
              <template #default="{ row }">
                <CompatButton
                  v-if="row.status === 'PENDING'"
                  type="primary" size="small" link
                  @click="openDecideDialog(row)">处理</CompatButton>
                <span v-else class="text-muted">已完成</span>
              </template>
            </CompatTableColumn>
          </CompatTable>
        </template>
      </template>
    </UCard>

    <DocumentTraceDrawer
      v-model="documentTraceVisible"
      title="调拨单单据追踪"
      anchor-label="调拨单"
      :fetcher="loadDocumentTrace"
    />
  </div>

  <!-- 差异处理 Dialog -->
  <CompatDialog
    v-model="decideDialogVisible"
    title="调拨差异处理"
    width="480px"
    :close-on-click-modal="false">
    <template v-if="decidingDiff">
      <CompatDescriptions :column="1" border size="small" style="margin-bottom:16px">
        <CompatDescriptionsItem label="差异单号">{{ decidingDiff.diffNumber }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="品名">{{ decidingDiff.itemName || '-' }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="发货量">{{ decidingDiff.shippedQuantity }} {{ localizedUnit(decidingDiff.unit) }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="实收量">{{ decidingDiff.receivedQuantity }} {{ localizedUnit(decidingDiff.unit) }}</CompatDescriptionsItem>
        <CompatDescriptionsItem label="差异量">
          <span class="diff-qty">-{{ decidingDiff.diffQuantity }} {{ localizedUnit(decidingDiff.unit) }}</span>
        </CompatDescriptionsItem>
        <CompatDescriptionsItem label="调拨单">{{ transfer?.transferNumber }}</CompatDescriptionsItem>
      </CompatDescriptions>
      <CompatForm label-width="90px">
        <CompatFormItem label="处理方式" required>
          <CompatRadioGroup v-model="decideForm.decision" style="display:flex; flex-direction:column; gap:8px">
            <CompatRadio value="FOUND_BACK">找回货物（差异货物已找回/补发）</CompatRadio>
            <CompatRadio value="WRITE_OFF_LOSS">核销损耗（记为运输/储存损耗）</CompatRadio>
            <CompatRadio value="TRANSFER_DAMAGE">转报损（货物破损，转入库存报损）</CompatRadio>
          </CompatRadioGroup>
        </CompatFormItem>
        <CompatFormItem label="备注">
          <CompatInput
            v-model="decideForm.notes"
            type="textarea" :rows="2"
            placeholder="可填写差异原因或处理说明" />
        </CompatFormItem>
      </CompatForm>
    </template>
    <template #footer>
      <CompatButton @click="decideDialogVisible = false">取消</CompatButton>
      <CompatButton type="primary" :loading="decideSubmitting" @click="submitDecide">确认处理</CompatButton>
    </template>
  </CompatDialog>

  <!-- 取消原因 dialog；审批拒绝由统一 OA 提交 -->
  <CompatDialog
    v-model="reasonDialogVisible"
    title="取消调拨单"
    width="420px"
    destroy-on-close
  >
    <CompatDescriptions v-if="transfer" :column="1" size="small" border style="margin-bottom:14px">
      <CompatDescriptionsItem label="调拨单号">{{ transfer.transferNumber || transfer.id }}</CompatDescriptionsItem>
      <CompatDescriptionsItem label="状态">{{ statusMap[transfer.status as string]?.text || transfer.status }}</CompatDescriptionsItem>
    </CompatDescriptions>
    <CompatForm label-width="80px">
      <CompatFormItem label="取消原因" required>
        <CompatSelect
          v-model="reasonSelect"
          placeholder="请选择原因"
          style="width: 100%"
        >
          <CompatOption
            v-for="opt in TRANSFER_REJECT_REASONS"
            :key="opt.value"
            :label="opt.label"
            :value="opt.value"
          />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem v-if="reasonSelect === '_other'" label="具体原因" required>
        <CompatInput
          v-model="reasonOtherText"
          type="textarea"
          :rows="2"
          placeholder="请填写具体原因"
          maxlength="200"
          show-word-limit
        />
      </CompatFormItem>
    </CompatForm>
    <template #footer>
      <CompatButton @click="reasonDialogVisible = false">关闭</CompatButton>
      <CompatButton
      type="warning"
        :loading="submitting"
        :disabled="!reasonSelect || (reasonSelect === '_other' && !reasonOtherText.trim())"
        @click="submitReasonAction"
      >
      确认取消
      </CompatButton>
    </template>
  </CompatDialog>
</template>

<style lang="scss" scoped>
.page-wrapper { height: 100%; width: 100%; display: flex; flex-direction: column; }
.page-card { flex: 1; display: flex; flex-direction: column;
  :deep(.el-card__header) { padding: 16px 20px; border-bottom: 1px solid var(--cs-border); }
  :deep(.el-card__body) { flex: 1; padding: 20px; overflow-y: auto; }
}
.card-header { display: flex; justify-content: space-between; align-items: center;
  .header-left { display: flex; align-items: center; gap: 12px;
    .page-title { font-size: 16px; font-weight: 600; color: var(--cs-text); }
  }
  .header-right { display: flex; gap: 8px; }
}
// PR #289 §B4 — stock shortage marker for "现有库存" column
.stock-shortage { color: var(--cs-danger); font-weight: 600; }
// 数量后缀的单位: 比数字弱一档, 不跟数字抢注意力, 但保证数字永远不是裸的。
.unit-suffix { margin-left: 4px; color: var(--cs-muted); font-size: 12px; }
// 调拨差异量红色高亮（少收警示）
.diff-qty { color: var(--cs-danger); font-weight: 600; }
.text-muted { color: var(--cs-muted); font-size: 12px; }
</style>
