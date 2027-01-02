<template>
  <div class="page">
    <div class="header">
      <h2>{{ t('production.productCost.title') }}</h2>
      <div class="controls">
        <CompatDatePicker v-model="range" type="daterange" value-format="YYYY-MM-DD" :clearable="false" />
        <CompatSelect v-model="selectedProduct" clearable filterable :placeholder="t('common.productFilter.placeholder')"
          :aria-label="t('common.productFilter.label')" style="width: 220px; max-width: 100%">
          <CompatOption v-for="[id, name] in productOptions" :key="id" :value="id" :label="name" />
        </CompatSelect>
        <CompatButton type="primary" :loading="loading" @click="load">{{ t('production.productCost.refresh') }}</CompatButton>
      </div>
    </div>
    <CompatAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <template v-else-if="result">
      <p>{{ result.basisLabel }} · {{ t('production.productCost.orderCount', { count: orderCount }) }}</p>
      <CompatAlert v-if="result.truncated" :title="t('production.productCost.truncated', { count: result.includedOrders })" type="warning" :closable="false" show-icon />
      <CompatAlert v-if="pageWarning" :title="pageWarning" type="warning" :closable="false" show-icon />
      <section v-if="bars.length" class="cost-breakdown">
        <h3>{{ t('common.bizHub.cost.byProductTitle') }}</h3>
        <ProductCostStack :bars="bars" :categories="[t('common.bizHub.cost.material'), t('common.bizHub.cost.labor')]" />
      </section>
      <CompatTable v-if="groups.length" :data="groups" border stripe scrollbar-always-on>
        <CompatTableColumn type="expand">
          <template #default="{ row }">
            <CompatTable :data="row.orders" border>
              <CompatTableColumn prop="orderNumber" :label="t('production.productCost.order')" min-width="150" />
              <CompatTableColumn :label="t('production.productCost.material')" min-width="130"><template #default="scope">{{ cell(scope.row.materialCost, row) }}</template></CompatTableColumn>
              <CompatTableColumn :label="t('production.productCost.labor')" min-width="130"><template #default="scope">{{ cell(scope.row.laborCost, row) }}</template></CompatTableColumn>
              <CompatTableColumn prop="outputQuantity" :label="t('production.productCost.output')" min-width="120" />
              <CompatTableColumn :label="t('production.productCost.unitCost')" min-width="140"><template #default="scope">{{ cell(scope.row.unitCost, row, true) }}</template></CompatTableColumn>
              <CompatTableColumn :label="t('production.productCost.exclusionReason')" min-width="180"><template #default="scope">{{ codeLabel('reason', scope.row.ineligibleReason) }}</template></CompatTableColumn>
            </CompatTable>
            <p v-for="(signal, i) in (masked || hiddenCost(row) ? [] : row.signals)" :key="i">{{ codeLabel('signal', signal.code) }} · {{ signal.orderNumber || '' }} {{ signal.value == null ? '' : `${(signal.value * 100).toFixed(1)}%` }} {{ signal.detail || '' }}</p>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="productName" :label="t('production.productCost.product')" min-width="180">
          <template #default="{ row }">
            {{ row.productName }}
            <div v-if="groupWarning(row)" class="cost-warning">{{ groupWarning(row) }}</div>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="unit" :label="t('production.productCost.unit')" min-width="100" />
        <CompatTableColumn :label="t('production.productCost.material')" min-width="140"><template #default="{ row }">{{ cell(row.sumMaterialCost, row) }}</template></CompatTableColumn>
        <CompatTableColumn :label="t('production.productCost.labor')" min-width="140"><template #default="{ row }">{{ cell(row.sumLaborCost, row) }}</template></CompatTableColumn>
        <CompatTableColumn prop="sumOutputQuantity" :label="t('production.productCost.output')" min-width="140" />
        <CompatTableColumn :label="t('production.productCost.unitCost')" min-width="150"><template #default="{ row }">{{ cell(row.weightedUnitCost, row) }}</template></CompatTableColumn>
        <CompatTableColumn prop="eligibleCount" :label="t('production.productCost.eligible')" min-width="130" />
      </CompatTable>
      <CompatEmpty v-else :description="t('production.productCost.empty')" />
    </template>
  </div>
</template>

<script setup lang="ts">
import { CompatAlert, CompatButton, CompatDatePicker, CompatEmpty, CompatOption, CompatSelect, CompatTable, CompatTableColumn } from '@/components/compat';
import { computed, onMounted, ref } from 'vue';
import { useT } from '@/i18n-pilot/useT';
import { get } from '@/api/request';
import ProductCostStack from './ProductCostStack.vue';
import { hiddenCost, groupCostBars } from './productCostBars';
import { usePermissionStore } from '@/store/modules/permission';
import { useAuthStore } from '@/store/modules/auth';
import { toDateString } from '@/utils/dateFormat';
import { usePageAiContexts } from '@/views/smart-bi/components/analysis/pageAiChat';
import { costReasons, incompleteCost, type CostStatus } from './costSummaryTotal';
import { productCostCell, type CostMask } from './productCost';

interface Order { orderNumber: string; materialCost: number | null; laborCost: number | null; outputQuantity: number | null; unitCost: number | null; ineligibleReason: string | null }
interface Signal { code: string; orderNumber: string | null; value: number | null; detail: string | null }
interface Group extends CostMask, CostStatus { productTypeId?: string; productName: string; unit: string; sumMaterialCost: number | null; sumLaborCost: number | null; sumOutputQuantity: number | null; weightedUnitCost: number | null; eligibleCount: number; orders: Order[]; signals: Signal[] }
interface Result extends CostMask, CostStatus { basisLabel: string; totalOrders: number; includedOrders: number; truncated: boolean; groups: Group[] }
const { t } = useT();
const auth = useAuthStore();
const end = new Date();
const range = ref<[string, string]>([toDateString(new Date(end.getTime() - 30 * 86400000)), toDateString(end)]);
const result = ref<Result | null>(null);
const loading = ref(false);
const error = ref('');
const permissions = usePermissionStore();
const masked = computed(() => !permissions.canViewPrice || hiddenCost(result.value));
const selectedProduct = ref('');
const groupId = (group: Group) => group.productTypeId || group.productName;
const productOptions = computed(() => new Map(result.value?.groups.map(g => [groupId(g), g.productName])));
const groups = computed(() => (result.value?.groups ?? []).filter(g => !selectedProduct.value || groupId(g) === selectedProduct.value));
const orderCount = computed(() => selectedProduct.value
  ? groups.value.reduce((count, group) => count + group.orders.length, 0)
  : result.value?.totalOrders);
const bars = computed(() => masked.value ? [] : groupCostBars(groups.value));
function cell(value: number | null, group: Group, detail = false) {
  return productCostCell(value, {
    priceMasked: masked.value || group.priceMasked,
    secretMasked: group.secretMasked || (!group.priceMasked && hiddenCost(group)),
  }, { price: t('production.productCost.masked'), secret: t('production.productCost.secret') }, detail);
}
const codeLabel = (kind: string, code: string | null) => {
  if (!code) return '—';
  const key = `production.productCost.${kind}.${code}`;
  const label = t(key);
  return label === key ? code : label;
};
function groupReasons(group: Group) {
  return [...costReasons(group), ...group.orders.filter(o => o.ineligibleReason).map(o => codeLabel('reason', o.ineligibleReason))];
}
function incompleteGroup(group: Group) {
  return !masked.value && !hiddenCost(group) && group.costComplete === false;
}
function groupWarning(group: Group) {
  return incompleteGroup(group) ? incompleteCost({}, groupReasons(group)) : '';
}
const pageWarning = computed(() => {
  const page = result.value;
  if (!page || !groups.value.length || masked.value) return '';
  const warnings = groups.value.filter(incompleteGroup);
  if (!warnings.length && (selectedProduct.value || page.costComplete !== false || groups.value.some(hiddenCost))) return '';
  return incompleteCost(selectedProduct.value ? {} : page, warnings.flatMap(groupReasons));
});
const dataSummary = computed(() => {
  const page = result.value;
  if (!page) return error.value || t('production.productCost.empty');
  const lines = groups.value.map(group => {
    const warning = groupWarning(group);
    return `${group.productName}: ${cell(group.weightedUnitCost, group)}${warning ? ' · costComplete=false · ' + warning : ''}`;
  });
  if (page.truncated) lines.unshift(t('production.productCost.truncated', { count: page.includedOrders }));
  if (pageWarning.value) lines.unshift('costComplete=false · ' + pageWarning.value);
  return lines.join('; ');
});
usePageAiContexts(computed(() => t('production.productCost.title')), computed(() => [{
  key: 'product-cost', title: t('production.productCost.title'), dataScope: range.value.join(' - '), dataSummary: dataSummary.value,
}]));
async function load() {
  if (!auth.factoryId || !range.value) return;
  loading.value = true; error.value = ''; result.value = null;
  try {
    const response = await get<Result>(`/${auth.factoryId}/production/cost-summary/by-product`, { params: { startDate: range.value[0], endDate: range.value[1] } });
    if (response.success && response.data) {
      result.value = response.data;
      if (!productOptions.value.has(selectedProduct.value)) selectedProduct.value = '';
    }
    else error.value = response.message || t('production.productCost.failed');
  } catch (e: unknown) { error.value = e instanceof Error ? e.message : t('production.productCost.failed'); }
  finally { loading.value = false; }
}
onMounted(load);
</script>

<style scoped>
.cost-breakdown { margin: 16px 0; padding: 16px; border: 1px solid var(--cs-border); border-radius: 8px; }
.cost-breakdown h3 { margin: 0 0 8px; font-size: 15px; }
.cost-warning { color: var(--cs-warning); }
.page { padding: 16px; }
.header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
.controls { display: flex; flex-wrap: wrap; gap: 8px; }
</style>
