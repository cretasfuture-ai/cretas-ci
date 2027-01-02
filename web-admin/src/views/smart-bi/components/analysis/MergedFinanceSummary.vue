<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { get } from '@/api/request';
import { i18n } from '@/i18n';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { toDateString } from '@/utils/dateFormat';
import type { PeriodRequest } from '../../financialDashboardState';

const props = defineProps<{ period: PeriodRequest }>();
const { t } = i18n.global;
const auth = useAuthStore();
const permissions = usePermissionStore();

interface SalesSummary {
  amountsHidden?: boolean;
  overview?: { kpiCards?: { key: string; rawValue: number | null }[] };
}
const summary = ref<SalesSummary>();
const loading = ref(false);
const error = ref('');
const hidden = computed(() => !permissions.canViewPrice || summary.value?.amountsHidden);
function metric(key: string) {
  const value = summary.value?.overview?.kpiCards?.find(card => card.key === key)?.rawValue;
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

// The sales endpoint reconciles completed sheets with imported rows. The finance
// subtypes can select the latest upload, so they cannot supply merged PBI charts.
watch([() => auth.factoryId, () => props.period], async ([factoryId, period], _, onCleanup) => {
  summary.value = undefined;
  error.value = '';
  if (!factoryId) {
    loading.value = false;
    error.value = t('common.bizHub.noFactory');
    return;
  }
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  const { signal } = controller;
  const { year, startMonth, endMonth } = period;
  // Dates are mandatory. Include Excel history through today, independent of POS Gold coverage.
  const params = period.periodType === 'all'
    ? { startDate: '1900-01-01', endDate: toDateString(new Date()) }
    : { startDate: toDateString(new Date(year, startMonth - 1, 1)), endDate: toDateString(new Date(year, endMonth, 0)) };
  loading.value = true;
  try {
    const response = await get<SalesSummary & { code?: number; data?: SalesSummary }>(
      `/${factoryId}/smart-bi/analysis/sales`, { params, signal },
    );
    if (signal.aborted) return;
    if (!response.success || !response.data) throw new Error(response.message || t('common.financePage.loadFailed'));
    const raw = response.data;
    summary.value = raw.code && raw.data ? raw.data : raw;
  } catch (e) {
    if (!signal.aborted) error.value = e instanceof Error ? e.message : t('common.financePage.loadFailed');
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}, { immediate: true });
</script>

<template>
  <UCard data-testid="merged-finance" aria-live="polite">
    <template #header>{{ t('common.dashboard.analysis.pbi.mergedSales') }}</template>
    <span v-if="loading">{{ t('common.status.loading') }}</span>
    <span v-else-if="error" role="alert">{{ error }}</span>
    <div v-else class="metrics">
      <span v-if="hidden">{{ t('common.dashboard.amountsHidden') }}</span>
      <span v-else>
        {{ t('common.sbi.salesPage.salesAmount') }}
        <strong>{{ metric('SALES_AMOUNT') ?? '—' }}</strong>
        {{ t('common.financePage.unitYuan') }}
      </span>
      <span>{{ t('common.sbi.salesPage.orderCount') }} <strong>{{ metric('ORDER_COUNT') ?? '—' }}</strong></span>
    </div>
    <p>{{ t('common.dashboard.analysis.pbi.mergedUnavailable') }}</p>
  </UCard>
</template>

<style scoped>
.metrics { display: flex; flex-wrap: wrap; gap: 24px; align-items: baseline; }
strong { font-size: 1.5rem; font-variant-numeric: tabular-nums; }
p { margin-top: 12px; color: var(--cs-muted); }
</style>
