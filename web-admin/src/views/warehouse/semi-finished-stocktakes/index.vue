<script setup lang="ts">
import { useT } from '@/i18n-pilot/useT';
import { userDisplayName } from '@/utils/userDisplayName';
import { ref, reactive, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get, post, put } from '@/api/request';
import {
  CompatAlert,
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
  CompatText,
} from '@/components/compat';
import { useWarehouseFeedback } from '../warehouseFeedback';
import type { TableRow } from '@/types/api';
// 盲盘录入契约 —— 账面数/差异只能经这几个出口露出来, 模板里不要直接读 row.systemQty
import {
  commitRowFromServer,
  countUncountedRows,
  isRowLocked,
  revealedDifference,
  revealedSystemQty,
  type BlindCountRow,
} from '../stocktakes/stocktakeCount';

// ────────────────────────────────────────────────────────────────────────────
// 半成品盘点 (Semi-finished stock-take) — SP7 式 + 审批
// 镜像 warehouse/stocktakes/index.vue, 目标改为 SemiFinishedInventory (半成品 WIP)。
// 无仓库维度 (半成品是工厂级 WIP); 明细行以 工序批次号 / 产品类型 / 单位 展示。
// ────────────────────────────────────────────────────────────────────────────
const { notify, confirmBox } = useWarehouseFeedback();
const { t } = useT();
const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('warehouse'));

const loading = ref(false);
const tableData = ref<TableRow[]>([]);
const pagination = ref({ page: 1, size: 20, total: 0 });
const statusFilter = ref('');

const statusMap: Record<string, { label: string; type: string }> = {
  INITIATED: { label: '已发起', type: 'info' },
  COUNTING: { label: '盘点中', type: 'warning' },
  PENDING_APPROVAL: { label: '待审批', type: 'warning' },
  APPROVED: { label: '已审批', type: 'success' },
  APPLIED: { label: '已应用', type: 'success' },
  REJECTED: { label: '已驳回', type: 'danger' },
};

// ────────────────────────────────────────────────────────────────────────────
// Load list
// ────────────────────────────────────────────────────────────────────────────
async function loadData() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const params: Record<string, unknown> = {
      page: Math.max(0, pagination.value.page - 1), // CompatPagination 1-based; backend 0-based
      size: pagination.value.size,
    };
    if (statusFilter.value) params.status = statusFilter.value;
    const res = await get(`/${factoryId.value}/semi-finished-stocktakes`, { params });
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

// ────────────────────────────────────────────────────────────────────────────
// Monthly prompt
// ────────────────────────────────────────────────────────────────────────────
const currentMonth = computed(() => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
});
const hasThisMonthTask = computed(() =>
  tableData.value.some((row) => String(row.periodMonth || '').startsWith(currentMonth.value))
);

// ────────────────────────────────────────────────────────────────────────────
// Initiate dialog
// ────────────────────────────────────────────────────────────────────────────
const initiateDialogVisible = ref(false);
const initiateLoading = ref(false);
const initiateForm = reactive({ periodMonth: currentMonth.value, notes: '' });

function openInitiateDialog() {
  initiateForm.periodMonth = currentMonth.value;
  initiateForm.notes = '';
  initiateDialogVisible.value = true;
}

async function submitInitiate() {
  if (!initiateForm.periodMonth) {
    notify.warning({ message: '请选择盘点月份', duration: 3000 });
    return;
  }
  initiateLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/semi-finished-stocktakes`, {
      periodMonth: initiateForm.periodMonth,
      notes: initiateForm.notes,
    });
    if (res.success) {
      notify.success({ message: '半成品盘点任务已发起', duration: 3000 });
      initiateDialogVisible.value = false;
      loadData();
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
// Detail dialog
// ────────────────────────────────────────────────────────────────────────────
const detailDialogVisible = ref(false);
const detailData = ref<TableRow | null>(null);
const diffPreview = ref<TableRow[]>([]);
const diffLoading = ref(false);

async function openDetail(row: TableRow) {
  detailData.value = row;
  detailDialogVisible.value = true;
  diffPreview.value = [];
  if (row.status === 'APPROVED' || row.status === 'APPLIED') {
    await loadDiffPreview(String(row.id));
  }
}

async function loadDiffPreview(stocktakeId: string) {
  diffLoading.value = true;
  try {
    const res = await get(`/${factoryId.value}/semi-finished-stocktakes/${stocktakeId}/diff-preview`);
    if (res.success && res.data) {
      diffPreview.value = res.data.diffLines || [];
    }
  } catch { /* silent */ } finally {
    diffLoading.value = false;
  }
}

// ────────────────────────────────────────────────────────────────────────────
// Count entry dialog (录入实盘数量)
// ────────────────────────────────────────────────────────────────────────────
const countDialogVisible = ref(false);
const countLoading = ref(false);
// 盲盘录入契约与原料盘点共用一份实现 (../stocktakes/stocktakeCount)，
// ⛔ 不在这里复制第二份 —— 同一条纪律有两份, 它一定会漂。
interface SemiFinishedCountRow extends BlindCountRow {
  id: string;
  batchNo: string;
  productTypeId: string;
  unit: string;
  notes: string;
}
const countItems = ref<SemiFinishedCountRow[]>([]);
const countStocktakeId = ref('');
const countStocktakeNo = ref('');
/** 本次会话里已提交过至少一行 —— 决定关闭时要不要刷新列表 */
const countCommittedAny = ref(false);
/** 正在提交的行 id, 只转这一行的 loading */
const countSubmittingRowId = ref('');
// 撤销小结告警点 (盘点期间被撤销过小结的半成品/成品批次, 提示核实实物)
const countWarnings = ref<Array<{ batchNo: string; message: string }>>([]);

async function openCountDialog(row: TableRow) {
  countStocktakeId.value = String(row.id);
  countStocktakeNo.value = String(row.stocktakeNo || row.id);
  countLoading.value = true;
  countDialogVisible.value = true;
  countWarnings.value = [];
  try {
    const res = await get(`/${factoryId.value}/semi-finished-stocktakes/${row.id}`);
    if (res.success && res.data) {
      countWarnings.value = (res.data.warnings || []) as Array<{ batchNo: string; message: string }>;
      const items = res.data.items || [];
      countItems.value = items.map((item: TableRow) => ({
        id: String(item.id),
        batchNo: String(item.intermediateBatchNo || ''),
        productTypeId: String(item.productTypeId || ''),
        unit: String(item.unit || ''),
        systemQty: Number(item.systemQty ?? 0),
        actualQty: item.actualQty != null ? Number(item.actualQty) : null,
        notes: String(item.notes || ''),
        // 服务端已有实盘数 = 这行上一轮就提交过 ⇒ 已锁定, 账面/差异可见
        committed: item.actualQty != null,
        differenceQty: item.differenceQty != null ? Number(item.differenceQty) : null,
        differenceType: item.differenceType != null ? String(item.differenceType) : null,
      }));
    }
  } catch (e) {
    notify.error({ message: String((e as Error).message || '加载失败'), duration: 0, showClose: true });
  } finally {
    countLoading.value = false;
  }
}

const countUncounted = computed(() => countUncountedRows(countItems.value));

/**
 * 盲盘: **逐行提交**。提交 = 落库 + 锁定 + 揭示账面/差异, 三件事同时发生。
 *
 * ⛔ 不做批量「保存暂存」—— 一次提交多行等于让人先把整张表填完再一起看差异,
 *    中途任何一行的差异都会污染后面几行的判断。逐行提交才保住行与行的独立性。
 *
 * backend PUT /items 收的是 { itemId, actualQty, notes } 的数组, actualQty
 * 服务端 @NotNull 且对**整个数组**校验, 所以这里只发这一行。
 */
async function submitCountRow(row: SemiFinishedCountRow) {
  if (isRowLocked(row)) return;
  if (row.actualQty == null) {
    notify.warning({ message: '请先填写本行实盘数量再提交', duration: 3000 });
    return;
  }
  countSubmittingRowId.value = row.id;
  try {
    const res = await put(
      `/${factoryId.value}/semi-finished-stocktakes/${countStocktakeId.value}/items`,
      [{ itemId: row.id, actualQty: row.actualQty, notes: row.notes }],
    );
    if (!res.success) {
      notify.error({ message: res.message || '提交失败', duration: 0, showClose: true });
      return;
    }
    // 差异回读服务端算的那一份 (SemiFinishedStocktakeItem.differenceQty)。
    // ⛔ 不在前端做 actualQty - systemQty。
    const detail = await get(`/${factoryId.value}/semi-finished-stocktakes/${countStocktakeId.value}`);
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
  await confirmBox(
    `确认提交半成品盘点任务 ${row.stocktakeNo || row.id} 审批？\n月份：${row.periodMonth}`,
    '提交审批',
    { confirmButtonText: '确认提交', cancelButtonText: '取消', type: 'warning' }
  ).catch(() => { throw new Error('cancel'); });

  submitLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/semi-finished-stocktakes/${row.id}/submit`, {});
    if (res.success) {
      notify.success({ message: '已提交审批', duration: 3000 });
      loadData();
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

// ────────────────────────────────────────────────────────────────────────────
// Approve dialog (财务审批)
// ────────────────────────────────────────────────────────────────────────────
const approveDialogVisible = ref(false);
const approveLoading = ref(false);
const approveRow = ref<TableRow | null>(null);
const approveNote = ref('');

function openApproveDialog(row: TableRow) {
  approveRow.value = row;
  approveNote.value = '';
  approveDialogVisible.value = true;
}

async function submitApprove() {
  if (!approveRow.value) return;
  approveLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/semi-finished-stocktakes/${approveRow.value.id}/approve`, { notes: approveNote.value });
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
  { value: 'RECOUNT_NEEDED', label: '需要重盘' },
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
    const res = await post(`/${factoryId.value}/semi-finished-stocktakes/${rejectRow.value.id}/reject`, { reason });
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
// Apply diff (审批后)
// ────────────────────────────────────────────────────────────────────────────
const applyLoading = ref(false);

async function applyDiff(row: TableRow) {
  await confirmBox(
    `确认将半成品盘点 ${row.stocktakeNo || row.id} 的差异应用到库存？\n月份：${row.periodMonth}\n⚠️ 此操作会把半成品可用量校准为实盘数，不可撤销。`,
    '应用盘点差异',
    { confirmButtonText: '确认应用', cancelButtonText: '取消', type: 'warning' }
  ).catch(() => { throw new Error('cancel'); });

  applyLoading.value = true;
  try {
    const res = await post(`/${factoryId.value}/semi-finished-stocktakes/${row.id}/apply`, {});
    if (res.success) {
      notify.success({ message: '盘点差异已应用到半成品库存', duration: 3000 });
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

onMounted(() => loadData());
</script>

<template>
  <div class="page-container">
    <div class="page-header">
      <h2>半成品盘点</h2>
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
        <CompatButton v-if="canWrite" type="primary" icon="i-lucide-plus" @click="openInitiateDialog">
          发起盘点
        </CompatButton>
      </div>
    </div>

    <CompatAlert
      v-if="!hasThisMonthTask && !loading"
      :title="`本月 (${currentMonth}) 尚未创建半成品盘点任务，建议每月发起一次盘点。`"
      type="warning"
      show-icon
      :closable="false"
      style="margin-bottom: 16px"
    />

    <CompatAlert
      type="info"
      show-icon
      :closable="false"
      title="半成品实盘数录入后暂存，审批通过后才正式把可用量校准为实盘数。"
      style="margin-bottom: 16px"
    />

    <UCard class="page-card">
      <CompatTable :loading="loading" :data="tableData" row-key="id" stripe>
        <CompatTableColumn label="盘点单号" prop="stocktakeNo" min-width="180" />
        <CompatTableColumn label="盘点月份" prop="periodMonth" width="110" />
        <CompatTableColumn label="状态" width="110">
          <template #default="{ row }">
            <CompatTag :type="(statusMap[String(row.status)]?.type as 'info' | 'warning' | 'success' | 'danger') || 'info'" size="small">
              {{ statusMap[String(row.status)]?.label || row.status }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn :label="t('common.userDisplay.initiator')" prop="initiatedByName" width="110">
          <template #default="{ row }">{{ userDisplayName(row.initiatedByName) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="发起时间" prop="initiatedAt" min-width="160">
          <template #default="{ row }">
            {{ row.initiatedAt ? String(row.initiatedAt).replace('T', ' ').slice(0, 16) : '—' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn :label="t('common.userDisplay.approver')" prop="approvedByName" width="110">
          <template #default="{ row }">{{ row.approvedBy == null && !row.approvedByName ? '—' : userDisplayName(row.approvedByName) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="300" fixed="right">
          <template #default="{ row }">
            <CompatButton size="small" icon="i-lucide-eye" @click="openDetail(row)">查看</CompatButton>
            <CompatButton
              v-if="canWrite && (row.status === 'INITIATED' || row.status === 'COUNTING')"
              size="small"
              type="primary"
              icon="i-lucide-pencil"
              @click="openCountDialog(row)"
            >录入</CompatButton>
            <CompatButton
              v-if="canWrite && (row.status === 'INITIATED' || row.status === 'COUNTING')"
              size="small"
              type="warning"
              :loading="submitLoading"
              @click="submitForApproval(row)"
            >提交审批</CompatButton>
            <CompatButton
              v-if="canWrite && row.status === 'PENDING_APPROVAL'"
              size="small"
              type="success"
              icon="i-lucide-check"
              @click="openApproveDialog(row)"
            >审批</CompatButton>
            <CompatButton
              v-if="canWrite && row.status === 'PENDING_APPROVAL'"
              size="small"
              type="danger"
              icon="i-lucide-x"
              @click="openRejectDialog(row)"
            >驳回</CompatButton>
            <CompatButton
              v-if="canWrite && row.status === 'APPROVED'"
              size="small"
              type="danger"
              :loading="applyLoading"
              @click="applyDiff(row)"
            >应用差异</CompatButton>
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
    <CompatDialog v-model="initiateDialogVisible" title="发起半成品盘点任务" width="480px">
      <CompatAlert
        type="info"
        show-icon
        :closable="false"
        title="发起后系统自动快照当前全部「可用」半成品行的账面数量，供逐行录入实盘数。"
        style="margin-bottom: 16px"
      />
      <CompatForm label-width="100px">
        <CompatFormItem label="盘点月份" required>
          <CompatInput v-model="initiateForm.periodMonth" placeholder="YYYY-MM" style="width: 160px" />
          <span style="margin-left: 8px; color: var(--cs-muted); font-size: 12px">格式: 2026-06</span>
        </CompatFormItem>
        <CompatFormItem label="备注">
          <CompatInput v-model="initiateForm.notes" type="textarea" :rows="2" placeholder="可选" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="initiateDialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="initiateLoading" @click="submitInitiate">确认发起</CompatButton>
      </template>
    </CompatDialog>

    <!-- ──────────────── Detail Dialog ──────────────── -->
    <CompatDialog v-model="detailDialogVisible" :title="`半成品盘点详情 — ${detailData?.stocktakeNo || ''}`" width="760px">
      <template v-if="detailData">
        <CompatDescriptions :column="2" border>
          <CompatDescriptionsItem label="盘点单号">{{ detailData.stocktakeNo }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="状态">
            <CompatTag :type="(statusMap[String(detailData.status)]?.type as 'info' | 'warning' | 'success' | 'danger') || 'info'" size="small">
              {{ statusMap[String(detailData.status)]?.label || detailData.status }}
            </CompatTag>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="盘点月份">{{ detailData.periodMonth }}</CompatDescriptionsItem>
          <CompatDescriptionsItem :label="t('common.userDisplay.initiator')">{{ userDisplayName(detailData.initiatedByName) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="发起时间">{{ detailData.initiatedAt ? String(detailData.initiatedAt).replace('T', ' ').slice(0, 16) : '—' }}</CompatDescriptionsItem>
          <CompatDescriptionsItem v-if="detailData.approvedBy" :label="t('common.userDisplay.approver')">{{ userDisplayName(detailData.approvedByName) }}</CompatDescriptionsItem>
          <CompatDescriptionsItem v-if="detailData.rejectReason" label="驳回原因" :span="2">
            <CompatText type="danger">{{ detailData.rejectReason }}</CompatText>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem v-if="detailData.notes" label="备注" :span="2">{{ detailData.notes }}</CompatDescriptionsItem>
        </CompatDescriptions>

        <div v-if="detailData.status === 'APPROVED' || detailData.status === 'APPLIED'" style="margin-top: 20px">
          <div style="font-weight: 600; margin-bottom: 8px; color: var(--cs-primary)">
            盘点差异预览
            <CompatText type="warning" style="font-size: 12px; margin-left: 8px">（已审批，应用后校准库存）</CompatText>
          </div>
          <CompatTable :loading="diffLoading" :data="diffPreview" size="small" border>
            <CompatTableColumn label="工序批次号" prop="intermediateBatchNo" min-width="150" />
            <CompatTableColumn label="产品类型" prop="productTypeId" min-width="110" />
            <CompatTableColumn label="单位" prop="unit" width="70" />
            <CompatTableColumn label="系统库存" prop="systemQty" width="100" align="right" />
            <CompatTableColumn label="实盘数量" prop="actualQty" width="100" align="right">
              <template #default="{ row }">{{ row.actualQty ?? '—' }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="差异" prop="differenceQty" width="90" align="right">
              <template #default="{ row }">
                <span :style="{ color: Number(row.differenceQty) < 0 ? 'var(--cs-danger)' : Number(row.differenceQty) > 0 ? 'var(--cs-success)' : '' }">
                  {{ row.differenceQty != null ? (Number(row.differenceQty) > 0 ? '+' : '') + row.differenceQty : '—' }}
                </span>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="类型" prop="differenceType" width="80">
              <template #default="{ row }">
                <CompatTag v-if="row.differenceType === 'SURPLUS'" type="success" size="small">盘盈</CompatTag>
                <CompatTag v-else-if="row.differenceType === 'SHORTAGE'" type="danger" size="small">盘亏</CompatTag>
                <CompatTag v-else-if="row.differenceType === 'MATCH'" type="info" size="small">平衡</CompatTag>
                <span v-else>—</span>
              </template>
            </CompatTableColumn>
          </CompatTable>
        </div>
      </template>
      <template #footer>
        <CompatButton @click="detailDialogVisible = false">关闭</CompatButton>
      </template>
    </CompatDialog>

    <!-- ──────────────── Count Entry Dialog ──────────────── -->
    <CompatDialog v-model="countDialogVisible" :title="`录入实盘数量 — ${countStocktakeNo}`" width="820px">
      <!-- 撤销小结告警点: 本期间被撤销过小结的半成品/成品批次, 提示核实实物 -->
      <CompatAlert
        v-if="countWarnings.length > 0"
        type="warning"
        show-icon
        :closable="false"
        title="本期间有撤销过小结的批次，请核实实物："
        style="margin-bottom: 12px"
      >
        <ul style="margin: 4px 0 0; padding-left: 18px;">
          <li v-for="(w, i) in countWarnings" :key="i">{{ w.message }}</li>
        </ul>
      </CompatAlert>
      <CompatAlert
        type="info"
        show-icon
        :closable="false"
        title="盲盘：先数实物、填数量、点“提交”，提交后才显示账面数量和差异，且该行不可再改。提交后仍为暂存，审批并批准后才把半成品可用量校准为实盘数。"
        style="margin-bottom: 16px"
      />
      <div style="margin-bottom: 12px">
        <CompatText :type="countUncounted > 0 ? 'warning' : 'success'">
          {{ countUncounted > 0 ? `尚有${countUncounted}行未提交` : '全部行已提交' }}
        </CompatText>
      </div>
      <CompatTable :loading="countLoading" :data="countItems" size="small" border>
        <CompatTableColumn label="工序批次号" prop="batchNo" min-width="150" />
        <CompatTableColumn label="产品类型" prop="productTypeId" min-width="100" />
        <!-- 账面数量: 本行提交之后才露出来 (盲盘)。⛔ 不要改回直接读 row.systemQty -->
        <CompatTableColumn label="账面数量" width="120" align="right">
          <template #default="{ row }">
            <span v-if="revealedSystemQty(row) !== null">{{ revealedSystemQty(row) }} {{ row.unit }}</span>
            <span v-else style="color: var(--cs-muted)">提交后显示</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="实盘数量" width="140">
          <template #default="{ row }">
            <CompatInputNumber
              v-model="row.actualQty"
              :min="0"
              :precision="2"
              size="small"
              style="width: 120px"
              placeholder="实盘数量"
              :disabled="isRowLocked(row)"
            />
          </template>
        </CompatTableColumn>
        <!-- 差异: 取服务端算好的 differenceQty; 前端不再做 actualQty - systemQty -->
        <CompatTableColumn label="差异" width="110" align="right">
          <template #default="{ row }">
            <span v-if="revealedDifference(row) !== null">
              <span :style="{ color: Number(revealedDifference(row)) < 0 ? 'var(--cs-danger)' : Number(revealedDifference(row)) > 0 ? 'var(--cs-success)' : '' }">
                {{ Number(revealedDifference(row)) > 0 ? '+' : '' }}{{ revealedDifference(row) }}
              </span>
            </span>
            <span v-else style="color: var(--cs-muted)">提交后显示</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="提交" width="120" align="center">
          <template #default="{ row }">
            <CompatTag v-if="isRowLocked(row)" type="success" size="small" disable-transitions>已提交锁定</CompatTag>
            <CompatButton
              v-else
              size="small"
              type="primary"
              :loading="countSubmittingRowId === row.id"
              :disabled="row.actualQty == null"
              :aria-label="`提交 ${row.batchNo} 的实盘数量`"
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
      <template #footer>
        <!-- 逐行提交, 没有批量保存 —— 关闭只是关闭, 不会再落任何数据 -->
        <CompatButton type="primary" @click="closeCountDialog">关闭</CompatButton>
      </template>
    </CompatDialog>

    <!-- ──────────────── Approve Dialog ──────────────── -->
    <CompatDialog v-model="approveDialogVisible" title="审批半成品盘点任务" width="480px">
      <template v-if="approveRow">
        <CompatDescriptions :column="2" border style="margin-bottom: 16px">
          <CompatDescriptionsItem label="盘点单号">{{ approveRow.stocktakeNo }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="盘点月份">{{ approveRow.periodMonth }}</CompatDescriptionsItem>
          <CompatDescriptionsItem :label="t('common.userDisplay.initiator')">{{ userDisplayName(approveRow.initiatedByName) }}</CompatDescriptionsItem>
        </CompatDescriptions>
        <CompatForm label-width="80px">
          <CompatFormItem label="审批备注">
            <CompatInput v-model="approveNote" type="textarea" :rows="2" placeholder="可选" />
          </CompatFormItem>
        </CompatForm>
        <CompatAlert type="warning" show-icon :closable="false" title="审批后差异数据锁定，可进一步「应用差异」把可用量校准为实盘数。" />
      </template>
      <template #footer>
        <CompatButton @click="approveDialogVisible = false">取消</CompatButton>
        <CompatButton type="success" :loading="approveLoading" @click="submitApprove">确认审批通过</CompatButton>
      </template>
    </CompatDialog>

    <!-- ──────────────── Reject Dialog ──────────────── -->
    <CompatDialog v-model="rejectDialogVisible" title="驳回半成品盘点任务" width="480px">
      <template v-if="rejectRow">
        <CompatDescriptions :column="2" border style="margin-bottom: 16px">
          <CompatDescriptionsItem label="盘点单号">{{ rejectRow.stocktakeNo }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="盘点月份">{{ rejectRow.periodMonth }}</CompatDescriptionsItem>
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
  </div>
</template>

<style scoped>
.page-container {
  padding: 20px;
  background: var(--cs-bg);
  min-height: 100%;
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
</style>
