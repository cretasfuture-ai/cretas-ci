<script setup lang="ts">
import {
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatIcon,
  CompatInput,
  CompatPagination,
  CompatTable,
  CompatTableColumn,
  CompatTabPane,
  CompatTabs,
  CompatTag,
} from '@/components/compat';
import { ref, computed, onMounted, watch } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get } from '@/api/request';

const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canHRManage = computed(() => permissionStore.canWrite('hr'));

type BalanceRow = {
  id: string;
  userId: number;
  yearMonth: string;
  earnedThisMonth: number;
  usedThisMonth: number;
  availableHours: number;
  lastCalculatedAt?: string;
};

type LedgerEntry = {
  id: string;
  userId: number;
  transactionType: 'EARN' | 'USE';
  hours: number;
  sourceType: 'OT_APPROVED' | 'LEAVE_APPROVED' | 'MANUAL_ADJUST';
  sourceRefId?: string;
  yearMonth: string;
  balanceAfterHours: number;
  note?: string;
  operatorId?: number;
  createdAt?: string;
};

const SOURCE_TYPE_LABEL: Record<string, string> = {
  OT_APPROVED: '加班审批',
  LEAVE_APPROVED: '调休假审批',
  MANUAL_ADJUST: 'HR 手工调整',
};

const TXN_TYPE_LABEL: Record<string, string> = {
  EARN: '入账',
  USE: '出账',
};

const activeTab = ref<'mine' | 'factory'>('mine');
const loading = ref(false);
const tableData = ref<BalanceRow[]>([]);

const factoryYearMonth = ref<string>(currentYearMonth());

// Ledger drill-down dialog
const ledgerDialogOpen = ref(false);
const ledgerLoading = ref(false);
const ledgerData = ref<LedgerEntry[]>([]);
const ledgerTotal = ref(0);
const ledgerPage = ref(0);
const ledgerSize = ref(50);
const ledgerForUserId = ref<number | null>(null);
const ledgerForUserLabel = ref<string>('');

function currentYearMonth(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

onMounted(() => { loadMine(); });
watch(activeTab, () => { activeTab.value === 'mine' ? loadMine() : loadFactory(); });

async function loadMine(): Promise<void> {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await get<BalanceRow[]>(`/${factoryId.value}/hr/comptime-balances/mine`);
    tableData.value = res.success && Array.isArray(res.data) ? res.data : [];
  } catch (e) {
    console.error('加载我的调休余额失败:', e);
    tableData.value = [];
  } finally {
    loading.value = false;
  }
}

async function loadFactory(): Promise<void> {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await get<BalanceRow[]>(`/${factoryId.value}/hr/comptime-balances`, {
      params: { yearMonth: factoryYearMonth.value },
    });
    tableData.value = res.success && Array.isArray(res.data) ? res.data : [];
  } catch (e) {
    console.error('加载工厂调休余额失败:', e);
    tableData.value = [];
  } finally {
    loading.value = false;
  }
}

async function openLedger(row: BalanceRow, isMine: boolean): Promise<void> {
  ledgerForUserId.value = row.userId;
  ledgerForUserLabel.value = isMine ? '我的明细' : `员工 ${row.userId} 明细`;
  ledgerPage.value = 0;
  ledgerDialogOpen.value = true;
  await loadLedger(isMine);
}

async function loadLedger(isMine: boolean): Promise<void> {
  if (!factoryId.value || ledgerForUserId.value == null) return;
  ledgerLoading.value = true;
  try {
    const url = isMine
      ? `/${factoryId.value}/hr/comptime-balances/mine/ledger`
      : `/${factoryId.value}/hr/comptime-balances/users/${ledgerForUserId.value}/ledger`;
    const res = await get<{ content: LedgerEntry[]; totalElements: number }>(url, {
      params: { page: ledgerPage.value, size: ledgerSize.value },
    });
    if (res.success && res.data && typeof res.data === 'object' && 'content' in res.data) {
      ledgerData.value = res.data.content;
      ledgerTotal.value = res.data.totalElements;
    } else {
      ledgerData.value = [];
      ledgerTotal.value = 0;
    }
  } catch (e) {
    console.error('加载 ledger 失败:', e);
    ledgerData.value = [];
  } finally {
    ledgerLoading.value = false;
  }
}

function onLedgerPage(page: number): void {
  ledgerPage.value = page - 1;
  // re-load with current tab context
  loadLedger(activeTab.value === 'mine');
}
</script>

<template>
  <div class="comptime-balance-page" style="padding: 16px;">
    <UCard>
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px;">
        <div>
          <h2 style="margin: 0;">调休账单</h2>
          <p style="margin: 4px 0 0 0; color: var(--cs-muted); font-size: 13px;">
            加班审批通过后自动入账 (EARN), 调休假审批通过后自动出账 (USE). 跨月累计.
          </p>
        </div>
        <CompatButton icon="i-lucide-refresh-cw" @click="activeTab === 'mine' ? loadMine() : loadFactory()">刷新</CompatButton>
      </div>

      <CompatTabs v-model="activeTab">
        <CompatTabPane label="我的余额" name="mine" />
        <CompatTabPane v-if="canHRManage" label="工厂余额(HR)" name="factory" />
      </CompatTabs>

      <!-- 我的余额 -->
      <div v-if="activeTab === 'mine'">
        <CompatTable :data="tableData" :loading="loading" stripe>
          <CompatTableColumn prop="yearMonth" label="月份" width="120" />
          <CompatTableColumn prop="earnedThisMonth" label="本月入账(h)" width="140">
            <template #default="{ row }">
              <span style="color: #67c23a; font-weight: 500;">+{{ row.earnedThisMonth }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="usedThisMonth" label="本月出账(h)" width="140">
            <template #default="{ row }">
              <span style="color: #e6a23c; font-weight: 500;">-{{ row.usedThisMonth }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="availableHours" label="累计可用(h)" width="140">
            <template #default="{ row }">
              <span :style="{
                color: row.availableHours <= 0 ? '#f56c6c' : '#67c23a',
                fontWeight: 600,
                fontSize: '15px'
              }">
                {{ row.availableHours }}
              </span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="lastCalculatedAt" label="最近更新" width="180" />
          <CompatTableColumn label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <CompatButton link size="small" icon="i-lucide-file-text" @click="openLedger(row, true)">明细</CompatButton>
            </template>
          </CompatTableColumn>
          <!-- 防呆 R5: empty state with CTA -->
          <template #empty>
            <div style="padding: 40px 20px; text-align: center;">
              <CompatIcon :size="48" color="var(--cs-muted)" icon="i-lucide-file-text" />
              <p style="color: var(--cs-muted); margin: 16px 0 8px 0;">暂无累计调休</p>
              <p style="color: var(--cs-muted); font-size: 13px; margin: 0;">
                提交加班申请累积调休 credit (加班审批通过后自动入账)
              </p>
            </div>
          </template>
        </CompatTable>
      </div>

      <!-- 工厂余额 (HR) -->
      <div v-else>
        <CompatForm inline>
          <CompatFormItem label="月份">
            <CompatInput v-model="factoryYearMonth" placeholder="YYYY-MM" style="width: 140px;" @change="loadFactory" />
          </CompatFormItem>
        </CompatForm>
        <CompatTable :data="tableData" :loading="loading" stripe>
          <CompatTableColumn prop="userId" label="员工ID" width="100" />
          <CompatTableColumn prop="yearMonth" label="月份" width="120" />
          <CompatTableColumn prop="earnedThisMonth" label="本月入账(h)" width="140">
            <template #default="{ row }">
              <span style="color: #67c23a; font-weight: 500;">+{{ row.earnedThisMonth }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="usedThisMonth" label="本月出账(h)" width="140">
            <template #default="{ row }">
              <span style="color: #e6a23c; font-weight: 500;">-{{ row.usedThisMonth }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="availableHours" label="累计可用(h)" width="140">
            <template #default="{ row }">
              <span :style="{
                color: row.availableHours <= 0 ? '#f56c6c' : '#67c23a',
                fontWeight: 600,
                fontSize: '15px'
              }">
                {{ row.availableHours }}
              </span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <CompatButton link size="small" icon="i-lucide-eye" @click="openLedger(row, false)">明细</CompatButton>
            </template>
          </CompatTableColumn>
        </CompatTable>
      </div>
    </UCard>

    <!-- Ledger drill-down dialog -->
    <CompatDialog v-model="ledgerDialogOpen" :title="`调休账户明细 — ${ledgerForUserLabel}`" width="900px" destroy-on-close>
      <CompatTable :data="ledgerData" :loading="ledgerLoading" stripe size="small">
        <CompatTableColumn prop="createdAt" label="时间" width="170" />
        <CompatTableColumn prop="transactionType" label="类型" width="80">
          <template #default="{ row }">
            <CompatTag :type="row.transactionType === 'EARN' ? 'success' : 'warning'" size="small">
              {{ TXN_TYPE_LABEL[row.transactionType] || row.transactionType }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="hours" label="小时" width="100">
          <template #default="{ row }">
            <span :style="{
              color: row.transactionType === 'EARN' ? '#67c23a' : '#e6a23c',
              fontWeight: 500
            }">
              {{ row.transactionType === 'EARN' ? '+' : '-' }}{{ row.hours }}h
            </span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="balanceAfterHours" label="入账后余额" width="120">
          <template #default="{ row }">
            <span style="font-weight: 600;">{{ row.balanceAfterHours }}h</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="sourceType" label="来源" width="120">
          <template #default="{ row }">
            {{ SOURCE_TYPE_LABEL[row.sourceType] || row.sourceType }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="sourceRefId" label="原单号" width="200" show-overflow-tooltip>
          <template #default="{ row }">
            <code style="font-size: 12px; color: #606266;">{{ row.sourceRefId || '-' }}</code>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="note" label="备注" show-overflow-tooltip />
        <template #empty>
          <div style="padding: 24px; color: var(--cs-muted);">暂无明细</div>
        </template>
      </CompatTable>
      <div style="margin-top: 12px; display: flex; justify-content: flex-end;">
        <CompatPagination
          :current-page="ledgerPage + 1"
          :page-size="ledgerSize"
          :total="ledgerTotal"
          layout="total, prev, pager, next"
          @current-change="onLedgerPage"
        />
      </div>
    </CompatDialog>
  </div>
</template>
