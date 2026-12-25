<script setup lang="ts">
/**
 * Gold Preview — reads the 5 /api/smartbi/gold/* routes side-by-side.
 *
 * Phase B v0 of Unified Data Layer v1 spec (§5). This page is the visual
 * proof the new Gold pipeline serves displayable data. Vue pages will
 * eventually cut over from legacy endpoints to these same routes once
 * the Java shadow-read divergence stabilizes.
 *
 * Intentionally unopinionated — 4 result panels, minimal styling. We're
 * not replacing the Dashboard.vue page yet.
 */
import { computed, onMounted, ref } from 'vue';
import {
  CompatButton,
  CompatCol,
  CompatDatePicker,
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatRow,
  CompatStatistic,
  CompatTable,
  CompatTableColumn,
} from '@/components/compat';
import { useSmartBiBFeedback } from './smartBiBFeedback';
import { useRouter } from 'vue-router';
import {
  getChannelBreakdown,
  getDailyTrend,
  getDiscountBreakdown,
  getFinanceSummary,
  getKpiSummary,
  getTopProducts,
  type ChannelBreakdown,
  type DailyTrend,
  type DiscountBreakdown,
  type FinanceSummary,
  type KpiSummary,
  type TopProducts,
} from '@/api/smartbi/gold';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import TrustIndicator from '@/components/TrustIndicator.vue';

const { notify } = useSmartBiBFeedback();
const auth = useAuthStore();
const permissionStore = usePermissionStore();
const router = useRouter();
// canViewPrice: PR #520 pattern — entire page renders revenue/营收/客单价/etc;
// hide for non-PRICE_VIEW_ROLES (e.g. viewer) to avoid misleading empty UI.
// Defense-in-depth: outer <template v-if> wrapper (this PR) + inner per-cell v-if (#598).
const canViewPrice = computed(() => permissionStore.canViewPrice);

// 数据织网 Sub-Project C Day 24-25 POC: build cell-audit URL from a
// product row. Returns undefined when entityId/fieldName missing so the
// TrustIndicator hides its 查看来源 button (matches its prop contract).
function cellAuditUrl(row: { entityId?: string | null; fieldName?: string | null }): string | undefined {
  if (!row.entityId || !row.fieldName) return undefined;
  return `/audit/cell?type=product&id=${encodeURIComponent(row.entityId)}&field=${encodeURIComponent(row.fieldName)}`;
}

function onAudit(row: { entityId?: string | null; fieldName?: string | null }): void {
  const url = cellAuditUrl(row);
  if (url) router.push(url);
}

const factoryId = ref<string>(auth.factoryId || '');  // #840: no F001 fallback
const startDate = ref<string>('2025-01-01');
const endDate = ref<string>('2025-12-31');
const loading = ref<boolean>(false);
const lastLoadMs = ref<number>(0);

const kpi = ref<KpiSummary | null>(null);
const finance = ref<FinanceSummary | null>(null);
const trend = ref<DailyTrend | null>(null);
const products = ref<TopProducts | null>(null);
const channels = ref<ChannelBreakdown | null>(null);
const discounts = ref<DiscountBreakdown | null>(null);

const rmb = (n: number | null | undefined): string => {
  if (n == null) return '—';
  return '¥' + n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
};

const trendSummary = computed(() => {
  if (!trend.value || trend.value.points.length === 0) return { count: 0, avg: 0 };
  const count = trend.value.points.length;
  const total = trend.value.points.reduce((s, p) => s + p.revenue, 0);
  return { count, avg: total / count };
});

async function loadAll(): Promise<void> {
  if (!factoryId.value || !startDate.value || !endDate.value) {
    notify.warning('请填写 factory_id 和日期区间');
    return;
  }
  loading.value = true;
  const t0 = performance.now();
  try {
    const args = {
      factoryId: factoryId.value,
      startDate: startDate.value,
      endDate: endDate.value,
    };
    // Fire all 6 in parallel — independent Gold reads.
    const [kpiR, financeR, trendR, productsR, channelsR, discountsR] = await Promise.all([
      getKpiSummary(args),
      getFinanceSummary({ ...args, topNStores: 5 }),
      getDailyTrend(args),
      getTopProducts({ ...args, topN: 10 }),
      getChannelBreakdown({ ...args, topN: 10 }),
      getDiscountBreakdown({ ...args, topN: 10 }),
    ]);
    kpi.value = kpiR;
    finance.value = financeR;
    trend.value = trendR;
    products.value = productsR;
    channels.value = channelsR;
    discounts.value = discountsR;
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    notify.error(`Gold 查询失败: ${msg}`);
  } finally {
    lastLoadMs.value = Math.round(performance.now() - t0);
    loading.value = false;
  }
}

onMounted(() => {
  loadAll();
});
</script>

<template>
  <div class="gold-preview">
    <UCard class="filter-card" variant="outline">
      <template #header>
        <div class="header-row">
          <span class="title">Gold Layer Preview</span>
          <span class="subtitle">Phase B v0 · 直接读 agg_* · 绕过 legacy Java 路径</span>
        </div>
      </template>
      <CompatForm :inline="true" size="default">
        <CompatFormItem label="Factory">
          <CompatInput v-model="factoryId" style="width: 140px" />
        </CompatFormItem>
        <CompatFormItem label="开始">
          <CompatDatePicker v-model="startDate" type="date" value-format="YYYY-MM-DD" />
        </CompatFormItem>
        <CompatFormItem label="结束">
          <CompatDatePicker v-model="endDate" type="date" value-format="YYYY-MM-DD" />
        </CompatFormItem>
        <CompatFormItem>
          <CompatButton type="primary" :loading="loading" @click="loadAll">刷新 5 路 Gold 查询</CompatButton>
          <span v-if="lastLoadMs" class="timing">上次耗时 {{ lastLoadMs }} ms</span>
        </CompatFormItem>
      </CompatForm>
    </UCard>

    <template v-if="canViewPrice">
    <CompatRow :gutter="16" class="kpi-row">
      <CompatCol v-if="canViewPrice" :span="6">
        <CompatStatistic title="总营收" :value="kpi?.revenue ?? 0" :precision="2" :formatter="(v: string | number) => rmb(Number(v))" />
      </CompatCol>
      <CompatCol :span="6">
        <CompatStatistic title="账单数" :value="kpi?.billCount ?? 0" />
      </CompatCol>
      <CompatCol v-if="canViewPrice" :span="6">
        <CompatStatistic title="客单价" :value="kpi?.avgBillValue ?? 0" :precision="2" :formatter="(v: string | number) => rmb(Number(v))" />
      </CompatCol>
      <CompatCol v-if="canViewPrice" :span="6">
        <CompatStatistic title="人均消费" :value="kpi?.avgPerCapita ?? 0" :precision="2" :formatter="(v: string | number) => rmb(Number(v))" />
      </CompatCol>
    </CompatRow>

    <CompatRow :gutter="16" class="kpi-row">
      <CompatCol :span="6">
        <CompatStatistic title="商品数/单" :value="kpi?.itemsPerBill ?? 0" :precision="2" />
      </CompatCol>
      <CompatCol :span="6">
        <CompatStatistic title="门店数" :value="kpi?.storeCount ?? 0" />
      </CompatCol>
      <CompatCol :span="6">
        <CompatStatistic title="活跃天数" :value="kpi?.dayCount ?? 0" />
      </CompatCol>
      <CompatCol :span="6">
        <CompatStatistic title="顾客总数" :value="kpi?.customerCount ?? 0" />
      </CompatCol>
    </CompatRow>

    <CompatRow :gutter="16">
      <CompatCol :span="12">
        <UCard variant="outline" class="panel">
          <template #header>
            <div class="panel-header">
              <span>门店 Top 5 (finance_summary)</span>
              <span class="meta">{{ finance?.topStores?.length ?? 0 }} rows</span>
            </div>
          </template>
          <CompatTable :data="finance?.topStores ?? []" size="small" stripe>
            <CompatTableColumn label="门店" prop="storeName" min-width="200" />
            <CompatTableColumn v-if="canViewPrice" label="营收" align="right" width="140">
              <template #default="{ row }">{{ rmb(row.revenue) }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="账单" prop="billCount" align="right" width="90" />
          </CompatTable>
        </UCard>
      </CompatCol>
      <CompatCol :span="12">
        <UCard variant="outline" class="panel">
          <template #header>
            <div class="panel-header">
              <span>商品 Top 10 (top_products)</span>
              <span class="meta">{{ products?.topProducts?.length ?? 0 }} rows · {{ products?.startMonth }} — {{ products?.endMonth }}</span>
            </div>
          </template>
          <CompatTable :data="products?.topProducts ?? []" size="small" stripe max-height="320">
            <CompatTableColumn label="商品" prop="productName" min-width="200" />
            <CompatTableColumn label="销量" prop="qtySold" align="right" width="90" />
            <CompatTableColumn v-if="canViewPrice" label="营收" align="right" width="120">
              <template #default="{ row }">{{ rmb(row.revenue) }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="数据置信度" width="240">
              <template #default="{ row }">
                <TrustIndicator
                  v-if="row.confidence != null"
                  :confidence="row.confidence"
                  :source="row.source ?? ''"
                  :cell-audit-url="cellAuditUrl(row)"
                  @audit="onAudit(row)"
                />
                <span v-else class="muted">—</span>
              </template>
            </CompatTableColumn>
          </CompatTable>
        </UCard>
      </CompatCol>
    </CompatRow>

    <CompatRow :gutter="16">
      <CompatCol :span="12">
        <UCard variant="outline" class="panel">
          <template #header>
            <div class="panel-header">
              <span>支付渠道 (channel_breakdown)</span>
              <span class="meta">{{ channels?.channels?.length ?? 0 }} rows<span v-if="canViewPrice"> · total {{ rmb(channels?.totalAmount ?? 0) }}</span></span>
            </div>
          </template>
          <CompatTable :data="channels?.channels ?? []" size="small" stripe max-height="320">
            <CompatTableColumn label="渠道" prop="channelName" min-width="150" />
            <CompatTableColumn v-if="canViewPrice" label="金额" align="right" width="130">
              <template #default="{ row }">{{ rmb(row.amount) }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="占比" align="right" width="80">
              <template #default="{ row }">{{ (row.sharePct ?? 0).toFixed(2) }}%</template>
            </CompatTableColumn>
            <CompatTableColumn label="账单" prop="billCount" align="right" width="80" />
          </CompatTable>
        </UCard>
      </CompatCol>
      <CompatCol :span="12">
        <UCard variant="outline" class="panel">
          <template #header>
            <div class="panel-header">
              <span>折扣/代金券 (discount_breakdown)</span>
              <span class="meta">{{ discounts?.discounts?.length ?? 0 }} rows<span v-if="canViewPrice"> · total {{ rmb(discounts?.totalAmount ?? 0) }}</span></span>
            </div>
          </template>
          <CompatTable :data="discounts?.discounts ?? []" size="small" stripe max-height="320">
            <CompatTableColumn label="折扣类型" prop="discountName" min-width="200" />
            <CompatTableColumn v-if="canViewPrice" label="金额" align="right" width="130">
              <template #default="{ row }">{{ rmb(row.amount) }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="占比" align="right" width="80">
              <template #default="{ row }">{{ (row.sharePct ?? 0).toFixed(2) }}%</template>
            </CompatTableColumn>
            <CompatTableColumn label="账单" prop="billCount" align="right" width="80" />
          </CompatTable>
        </UCard>
      </CompatCol>
    </CompatRow>

    <CompatRow :gutter="16">
      <CompatCol :span="24">
        <UCard variant="outline" class="panel">
          <template #header>
            <div class="panel-header">
              <span>日趋势 (daily_trend)</span>
              <span class="meta">{{ trendSummary.count }} 天 · 日均 {{ rmb(trendSummary.avg) }}</span>
            </div>
          </template>
          <CompatTable :data="trend?.points ?? []" size="small" stripe max-height="320">
            <CompatTableColumn label="日期" prop="date" width="110" />
            <CompatTableColumn label="营收" align="right" width="140">
              <template #default="{ row }">{{ rmb(row.revenue) }}</template>
            </CompatTableColumn>
            <CompatTableColumn label="账单" prop="billCount" align="right" width="100" />
            <CompatTableColumn label="客单" align="right" width="120">
              <template #default="{ row }">{{ rmb(row.avgBillValue) }}</template>
            </CompatTableColumn>
          </CompatTable>
        </UCard>
      </CompatCol>
    </CompatRow>
    </template>
    <CompatEmpty v-else description="您没有查看价格/营收数据的权限" />
  </div>
</template>

<style scoped>
.gold-preview {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.filter-card .header-row {
  display: flex;
  align-items: baseline;
  gap: 12px;
}

.filter-card .title {
  font-size: 16px;
  font-weight: 600;
}

.filter-card .subtitle {
  font-size: 12px;
  color: var(--cs-muted);
}

.timing {
  margin-left: 12px;
  color: var(--cs-muted);
  font-size: 12px;
}

.kpi-row {
  background: var(--cs-surface-subtle);
  padding: 12px 16px;
  border-radius: 4px;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
}

.panel-header .meta {
  font-size: 12px;
  color: var(--cs-muted);
}

.panel {
  margin-bottom: 16px;
}

.muted {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
</style>
