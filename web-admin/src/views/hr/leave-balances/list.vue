<script setup lang="ts">
import {
  CompatButton,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
  CompatTabPane,
  CompatTabs,
} from '@/components/compat';
import { ref, computed, onMounted, watch } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { get } from '@/api/request';

const authStore = useAuthStore();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);
const canWrite = computed(() => permissionStore.canWrite('hr'));

type BalanceRow = {
  id: string;
  userId: number;
  leaveType: string;
  yearMonth: string;
  earnedHours: number;
  usedHours: number;
  balanceHours: number;
  lastCalculatedAt?: string;
};

const LEAVE_TYPE_LABEL: Record<string, string> = {
  SICK: '病假', PERSONAL: '事假', ANNUAL: '年假', MARRIAGE: '婚假',
  FUNERAL: '丧假', MATERNITY: '产假', PATERNITY: '陪产假',
  COMPTIME: '调休', OTHER: '其它',
};

const activeTab = ref<'mine' | 'factory'>('mine');
const loading = ref(false);
const tableData = ref<BalanceRow[]>([]);

const mineYearMonth = ref<string>('');  // 空 = 全部月份
const factoryYearMonth = ref<string>(currentYearMonth());
const factoryLeaveType = ref<string>('COMPTIME');

function currentYearMonth(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

onMounted(() => { loadMine(); });
watch(activeTab, () => { activeTab.value === 'mine' ? loadMine() : loadFactory(); });

async function loadMine() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const params: Record<string, string> = {};
    if (mineYearMonth.value) params.yearMonth = mineYearMonth.value;
    const res = await get(`/${factoryId.value}/hr/leave-balances/mine`, { params });
    if (res.success && res.data) {
      tableData.value = res.data as BalanceRow[];
    } else {
      tableData.value = [];
    }
  } catch (e) {
    console.error('加载我的余额失败:', e);
    tableData.value = [];
  } finally {
    loading.value = false;
  }
}

async function loadFactory() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await get(`/${factoryId.value}/hr/leave-balances`, {
      params: { leaveType: factoryLeaveType.value, yearMonth: factoryYearMonth.value }
    });
    if (res.success && res.data) {
      tableData.value = res.data as BalanceRow[];
    } else {
      tableData.value = [];
    }
  } catch (e) {
    console.error('加载工厂余额失败:', e);
    tableData.value = [];
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <div class="leave-balances-page" style="padding: 16px;">
    <UCard>
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px;">
        <h2 style="margin: 0;">假期余额</h2>
        <CompatButton icon="i-lucide-refresh-cw" @click="activeTab === 'mine' ? loadMine() : loadFactory()">刷新</CompatButton>
      </div>

      <CompatTabs v-model="activeTab">
        <CompatTabPane label="我的余额" name="mine" />
        <CompatTabPane v-if="canWrite" label="工厂余额(HR)" name="factory" />
      </CompatTabs>

      <!-- 我的余额 -->
      <div v-if="activeTab === 'mine'">
        <CompatForm inline>
          <CompatFormItem label="月份(留空看全部)">
            <CompatInput v-model="mineYearMonth" placeholder="YYYY-MM" style="width: 140px;" @change="loadMine" />
          </CompatFormItem>
        </CompatForm>
        <CompatTable :data="tableData" :loading="loading" stripe>
          <CompatTableColumn prop="yearMonth" label="月份" width="120" />
          <CompatTableColumn prop="leaveType" label="类型" width="120">
            <template #default="{ row }">{{ LEAVE_TYPE_LABEL[row.leaveType] || row.leaveType }}</template>
          </CompatTableColumn>
          <CompatTableColumn prop="earnedHours" label="累计获得(h)" />
          <CompatTableColumn prop="usedHours" label="已用(h)" />
          <CompatTableColumn prop="balanceHours" label="剩余(h)">
            <template #default="{ row }">
              <span :style="{ color: row.balanceHours <= 0 ? 'var(--cs-danger)' : 'var(--cs-success)', fontWeight: 600 }">
                {{ row.balanceHours }}
              </span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="lastCalculatedAt" label="最近计算" width="160" />
        </CompatTable>
      </div>

      <!-- 工厂余额 (HR) -->
      <div v-else>
        <CompatForm inline>
          <CompatFormItem label="类型">
            <CompatSelect v-model="factoryLeaveType" style="width: 140px;" @change="loadFactory">
              <CompatOption v-for="(label, val) in LEAVE_TYPE_LABEL" :key="val" :label="label" :value="val" />
            </CompatSelect>
          </CompatFormItem>
          <CompatFormItem label="月份">
            <CompatInput v-model="factoryYearMonth" placeholder="YYYY-MM" style="width: 140px;" @change="loadFactory" />
          </CompatFormItem>
        </CompatForm>
        <CompatTable :data="tableData" :loading="loading" stripe>
          <CompatTableColumn prop="userId" label="员工ID" width="100" />
          <CompatTableColumn prop="yearMonth" label="月份" width="120" />
          <CompatTableColumn prop="earnedHours" label="累计获得(h)" />
          <CompatTableColumn prop="usedHours" label="已用(h)" />
          <CompatTableColumn prop="balanceHours" label="剩余(h)">
            <template #default="{ row }">
              <span :style="{ color: row.balanceHours <= 0 ? 'var(--cs-danger)' : 'var(--cs-success)', fontWeight: 600 }">
                {{ row.balanceHours }}
              </span>
            </template>
          </CompatTableColumn>
        </CompatTable>
      </div>
    </UCard>
  </div>
</template>
