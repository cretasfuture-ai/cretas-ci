<script setup lang="ts">
import { CompatAlert, CompatButton, CompatDatePicker, CompatDialog, CompatDrawer, CompatForm, CompatFormItem, CompatInput, CompatInputNumber, CompatOption, CompatPagination, CompatSelect, CompatTable, CompatTableColumn, CompatTag, CompatTimeline, CompatTimelineItem } from '@/components/compat';
import { computed, onMounted, onBeforeUnmount, ref } from 'vue';
import { useT } from '@/i18n-pilot/useT';
import { effectiveLocale } from '@/i18n/preferences';
import { usePermissionStore } from '@/store/modules/permission';
import { ApiError, type ApiResponse } from '@/types/api';
import { getActiveWorkProcesses, type WorkProcessItem } from '@/api/processProduction';
import { listActiveProductTypes } from '@/api/processSecret';
import { getUnitCatalog, type UnitCatalogItem } from '@/api/unitContract';
import {
  copyLaborRules, getLaborRules, revocationReasons, revokeLaborRule, saveLaborRule,
  type LaborRuleEdit, type LaborRuleRevocationReason, type LaborRuleVersion,
} from '@/api/costLaborReview';

const props = defineProps<{ factoryId: string }>();
const { t } = useT();
const permissions = usePermissionStore();
const tx = (key: string, values?: Record<string, unknown>) => t(`production.costLaborRules.${key}`, values);
const canWrite = computed(() => permissions.canWrite('production') || permissions.canWrite('finance'));
const controller = new AbortController();
const versions = ref<LaborRuleVersion[]>([]);
const businessDate = ref('');
const amountsMasked = ref(true);
const loading = ref(true);
const saving = ref(false);
const error = ref('');
const actionError = ref('');
const notice = ref('');
const processOptions = ref<WorkProcessItem[]>([]);
const productOptions = ref<{ id: string; name: string }[]>([]);
const unitOptions = ref<UnitCatalogItem[]>([]);
const loadingOptions = ref(false);
const editorOpen = ref(false);
const editTarget = ref<LaborRuleVersion>();
const draft = ref<LaborRuleEdit>();
const historyId = ref<string>();
const historyOpen = ref(false);
const revokeTarget = ref<LaborRuleVersion>();
const revokeOpen = ref(false);
const reason = ref<LaborRuleRevocationReason>();
const detail = ref('');
const copyOpen = ref(false);
const page = ref(1);
const pageSize = 25;

const latest = computed(() => {
  const byId = new Map<string, LaborRuleVersion>();
  for (const version of versions.value) {
    if (!byId.has(version.ruleId)) byId.set(version.ruleId, version);
  }
  return [...byId.values()].sort((a, b) =>
    a.name.localeCompare(b.name, effectiveLocale.value) || a.ruleId.localeCompare(b.ruleId));
});
const visibleRules = computed(() => latest.value.slice((page.value - 1) * pageSize, page.value * pageSize));
const history = computed(() => versions.value.filter(version => version.ruleId === historyId.value));
const earliestEditDate = computed(() => {
  if (!editTarget.value) return '';
  const previous = editTarget.value.effectiveFrom ?? '';
  return previous > businessDate.value ? previous : businessDate.value;
});
const formValid = computed(() => {
  const value = draft.value;
  return value && value.name.trim() && value.unit && value.rate != null && value.rate > 0
    && Number.isInteger(value.priority) && value.effectiveFrom && value.effectiveFrom >= earliestEditDate.value
    && (!value.effectiveTo || value.effectiveTo >= value.effectiveFrom);
});

function checked<T>(response: ApiResponse<T>): T {
  if (!response.success || response.data == null) throw new ApiError(response.message || tx('operationError'));
  return response.data;
}

function message(caught: unknown) {
  if (caught instanceof ApiError && caught.actionHint) return `${caught.message} ${caught.actionHint}`;
  return caught instanceof Error ? caught.message : tx('operationError');
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const result = checked(await getLaborRules(props.factoryId, controller.signal));
    if (controller.signal.aborted) return;
    versions.value = result.versions;
    amountsMasked.value = result.amountsMasked;
    businessDate.value = result.businessDate;
    page.value = Math.min(page.value, Math.max(1, Math.ceil(latest.value.length / pageSize)));
  } catch (caught) {
    if (!controller.signal.aborted) error.value = message(caught);
  } finally {
    loading.value = false;
  }
}

function startEdit(rule?: LaborRuleVersion) {
  editTarget.value = rule;
  const from = earliestEditDate.value || businessDate.value;
  const end = rule?.effectiveTo && rule.effectiveTo >= from ? rule.effectiveTo : null;
  draft.value = {
    expectedVersion: rule?.version ?? null,
    name: rule?.name ?? '',
    processId: rule?.processId ?? null,
    processStageType: rule?.processStageType ?? null,
    productTypeId: rule?.productTypeId ?? null,
    basis: rule?.basis ?? 'PIECE',
    rate: rule?.rate ?? null,
    unit: rule?.unit ?? '',
    priority: rule?.priority ?? 0,
    effectiveFrom: from,
    effectiveTo: end,
  };
  actionError.value = '';
  editorOpen.value = true;
  void loadOptions();
}

async function loadOptions() {
  loadingOptions.value = true;
  try {
    const [processes, products, units] = await Promise.all([
      getActiveWorkProcesses(props.factoryId), listActiveProductTypes(props.factoryId), getUnitCatalog(props.factoryId),
    ]);
    processOptions.value = checked(processes);
    productOptions.value = checked(products);
    unitOptions.value = checked(units);
  } catch (caught) {
    if (editorOpen.value) actionError.value = message(caught);
  } finally {
    loadingOptions.value = false;
  }
}

function changeProcess(id: string | null) {
  if (!draft.value) return;
  draft.value.processId = id || null;
  if (id) draft.value.processStageType = null;
}

function changeBasis() {
  if (draft.value) draft.value.unit = draft.value.basis === 'TIME' ? 'hour' : '';
}

function startRevocation(rule: LaborRuleVersion) {
  revokeTarget.value = rule;
  reason.value = undefined;
  detail.value = '';
  actionError.value = '';
  revokeOpen.value = true;
}

async function commit(action: () => Promise<string>) {
  if (saving.value) return;
  saving.value = true;
  actionError.value = '';
  notice.value = '';
  try {
    notice.value = await action();
    await load();
  } catch (caught) {
    actionError.value = message(caught);
  } finally {
    saving.value = false;
  }
}

async function save() {
  if (!draft.value || !formValid.value) return;
  const payload = { ...draft.value, effectiveTo: draft.value.effectiveTo || null };
  await commit(async () => {
    const saved = checked(await saveLaborRule(props.factoryId, editTarget.value?.ruleId ?? null, payload));
    editorOpen.value = false;
    return tx('saved', { version: saved.version });
  });
}

async function revoke() {
  const rule = revokeTarget.value;
  const selected = reason.value;
  if (!rule || !selected || (selected === 'OTHER' && !detail.value.trim())) return;
  await commit(async () => {
    checked(await revokeLaborRule(props.factoryId, rule.ruleId, {
      expectedVersion: rule.version, reason: selected, detail: selected === 'OTHER' ? detail.value.trim() : null,
    }));
    revokeOpen.value = false;
    return tx('revoked');
  });
}

async function copy() {
  await commit(async () => {
    const receipt = checked(await copyLaborRules(props.factoryId));
    copyOpen.value = false;
    return tx('copied', { copied: receipt.copied, skipped: receipt.skipped });
  });
}

const processName = (id: string) => processOptions.value.find(process => process.id === id)?.processName ?? id;
const productName = (id: string) => productOptions.value.find(product => product.id === id)?.name ?? id;
const unitName = (code: string) => code === 'hour' ? tx('hour')
  : unitOptions.value.find(option => option.code === code)?.label ?? code;
const rateLabel = (rate: number | null) => rate == null ? '—'
  : new Intl.NumberFormat(effectiveLocale.value, {
    style: 'currency', currency: 'CNY', currencyDisplay: 'code', maximumFractionDigits: 4,
  }).format(rate);

onMounted(load);
onBeforeUnmount(() => controller.abort());
</script>

<template>
  <UCard data-testid="cost-labor-rules">
    <template #header>
      <div class="rule-toolbar">
        <h2>{{ tx('title') }}</h2>
        <div v-if="canWrite" class="rule-actions">
          <CompatButton :disabled="loading || !!error || saving" @click="actionError = ''; copyOpen = true">
            {{ tx('copy') }}
          </CompatButton>
          <CompatButton type="primary" :disabled="!businessDate || !!error || loading || saving" @click="startEdit()">
            {{ tx('create') }}
          </CompatButton>
        </div>
      </div>
    </template>
    <p>{{ tx('payrollFallbackPolicy') }}</p>
    <CompatAlert v-if="notice" :title="notice" type="success" show-icon @close="notice = ''" />
    <CompatAlert v-if="error" :title="error" type="error" show-icon :closable="false">
      <CompatButton link type="primary" @click="load">{{ tx('refresh') }}</CompatButton>
    </CompatAlert>
    <CompatTable v-else :loading="loading" :data="visibleRules" row-key="ruleId" :empty-text="tx('empty')" stripe>
      <CompatTableColumn :label="tx('name')" prop="name" min-width="150" />
      <CompatTableColumn :label="tx('process')" min-width="150">
        <template #default="{ row }">{{ row.processId ? processName(row.processId) : row.processStageType || tx('allProcesses') }}</template>
      </CompatTableColumn>
      <CompatTableColumn :label="tx('product')" min-width="130">
        <template #default="{ row }">{{ row.productTypeId ? productName(row.productTypeId) : tx('allProducts') }}</template>
      </CompatTableColumn>
      <CompatTableColumn :label="tx('basis')" min-width="110">
        <template #default="{ row }">{{ tx(row.basis) }}</template>
      </CompatTableColumn>
      <CompatTableColumn :label="tx('rate')" min-width="130">
        <template #default="{ row }">{{ amountsMasked ? tx('masked') : rateLabel(row.rate) }} / {{ unitName(row.unit) }}</template>
      </CompatTableColumn>
      <CompatTableColumn :label="tx('priority')" prop="priority" min-width="90" />
      <CompatTableColumn :label="tx('period')" min-width="190">
        <template #default="{ row }">{{ tx('periodValue', { from: row.effectiveFrom ?? '—', to: row.effectiveTo ?? '—' }) }}</template>
      </CompatTableColumn>
      <CompatTableColumn :label="tx('status')" min-width="105">
        <template #default="{ row }">
          <CompatTag effect="plain" :type="row.status === 'ACTIVE' ? 'success' : 'info'">{{ tx(row.status) }}</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn :label="tx('actions')" :min-width="canWrite ? 210 : 125">
        <template #default="{ row }">
          <CompatButton link type="primary" @click="historyId = row.ruleId; historyOpen = true">{{ tx('history') }}</CompatButton>
          <template v-if="canWrite && row.status !== 'REVOKED'">
            <CompatButton link type="primary" :disabled="saving" @click="startEdit(row)">{{ tx('edit') }}</CompatButton>
            <CompatButton link type="danger" :disabled="saving" @click="startRevocation(row)">{{ tx('revoke') }}</CompatButton>
          </template>
        </template>
      </CompatTableColumn>
    </CompatTable>
    <CompatPagination v-if="latest.length > pageSize && !error" v-model:current-page="page" class="rule-pagination"
      :page-size="pageSize" :total="latest.length" layout="prev, pager, next, total" />
  </UCard>

  <CompatDrawer v-model="historyOpen" :title="tx('historyFor', { name: history[0]?.name ?? '' })"
    size="min(760px, 95vw)" destroy-on-close>
    <p v-if="historyId" class="rule-id">{{ tx('ruleId', { id: historyId }) }}</p>
    <CompatTimeline>
      <CompatTimelineItem v-for="version in history" :key="version.version" :timestamp="version.createdAt">
        <h3>{{ tx('version', { version: version.version }) }} · {{ version.name }} · {{ tx(version.status) }}</h3>
        <p>{{ tx('periodValue', { from: version.effectiveFrom ?? '—', to: version.effectiveTo ?? '—' }) }}
          · {{ version.processId ? processName(version.processId) : version.processStageType || tx('allProcesses') }}
          · {{ version.productTypeId ? productName(version.productTypeId) : tx('allProducts') }}</p>
        <p>{{ tx(version.basis) }} · {{ amountsMasked ? tx('masked') : rateLabel(version.rate) }} / {{ unitName(version.unit) }}
          · {{ tx('priority') }} {{ version.priority ?? '—' }}</p>
        <p v-if="version.tier2Rate != null || version.tier3Rate != null">
          {{ tx('tiers', { first: version.tier1Threshold ?? '—', second: version.tier2Threshold ?? '—',
            secondRate: rateLabel(version.tier2Rate), thirdRate: rateLabel(version.tier3Rate) }) }}
        </p>
        <p>{{ tx(version.source) }} <span v-if="version.sourcePayrollRuleId">#{{ version.sourcePayrollRuleId }}</span>
          · {{ tx('actor', { id: version.createdBy }) }}</p>
        <p v-if="version.revocationReason">
          {{ tx('reason') }} · {{ tx(version.revocationReason) }}<span v-if="version.revocationDetail"> · {{ version.revocationDetail }}</span>
        </p>
      </CompatTimelineItem>
    </CompatTimeline>
  </CompatDrawer>

  <CompatDialog v-model="editorOpen" :title="editTarget ? tx('editFor', { name: editTarget.name }) : tx('create')"
    width="min(680px, 95vw)" :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
    <CompatAlert v-if="actionError" :title="actionError" type="error" :closable="false" show-icon />
    <CompatForm v-if="draft" :aria-busy="loadingOptions ? 'true' : undefined" :disabled="saving" class="rule-form" label-position="top">
      <CompatFormItem :label="tx('name')" required><CompatInput v-model="draft.name" maxlength="100" /></CompatFormItem>
      <CompatFormItem :label="tx('basis')" required>
        <CompatSelect v-model="draft.basis" @change="changeBasis">
          <CompatOption :label="tx('PIECE')" value="PIECE" />
          <CompatOption :label="tx('TIME')" value="TIME" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem :label="tx('process')">
        <CompatSelect :model-value="draft.processId" filterable clearable
          :placeholder="draft.processStageType || tx('allProcesses')" @change="changeProcess">
          <CompatOption v-if="draft.processId && !processOptions.some(option => option.id === draft?.processId)"
            :label="draft.processId" :value="draft.processId" />
          <CompatOption v-for="option in processOptions" :key="option.id" :label="option.processName" :value="option.id" />
        </CompatSelect>
        <CompatButton v-if="draft.processStageType" link type="primary" @click="draft.processStageType = null">
          {{ tx('allProcesses') }}
        </CompatButton>
      </CompatFormItem>
      <CompatFormItem :label="tx('product')">
        <CompatSelect v-model="draft.productTypeId" filterable clearable :placeholder="tx('allProducts')">
          <CompatOption v-if="draft.productTypeId && !productOptions.some(option => option.id === draft?.productTypeId)"
            :label="draft.productTypeId" :value="draft.productTypeId" />
          <CompatOption v-for="option in productOptions" :key="option.id" :label="option.name" :value="option.id" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem :label="tx('rate')" required>
        <CompatInputNumber v-model="draft.rate" :min="0.0001" :max="999999.9999" :precision="4" :controls="false" />
      </CompatFormItem>
      <CompatFormItem :label="tx('unit')" required>
        <span v-if="draft.basis === 'TIME'">{{ tx('hour') }}</span>
        <CompatSelect v-else v-model="draft.unit" filterable :placeholder="tx('chooseUnit')">
          <CompatOption v-if="draft.unit && !unitOptions.some(option => option.code === draft?.unit)"
            :label="draft.unit" :value="draft.unit" />
          <CompatOption v-for="option in unitOptions.filter(option => option.active !== false
            && ['MASS', 'VOLUME', 'LENGTH', 'AREA', 'COUNT', 'PACKAGE'].includes(option.dimension))"
            :key="option.code" :label="option.label" :value="option.code" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem :label="tx('from')" required>
        <CompatDatePicker v-model="draft.effectiveFrom" value-format="YYYY-MM-DD" type="date" :clearable="false" />
        <small v-if="earliestEditDate">{{ tx('earliest', { date: earliestEditDate }) }}</small>
      </CompatFormItem>
      <CompatFormItem :label="tx('to')">
        <CompatDatePicker v-model="draft.effectiveTo" value-format="YYYY-MM-DD" type="date" />
      </CompatFormItem>
      <CompatFormItem :label="tx('priority')" required>
        <CompatInputNumber v-model="draft.priority" :min="-2147483648" :max="2147483647" :step="1" :controls="false" />
      </CompatFormItem>
    </CompatForm>
    <div v-if="draft" class="rule-preview">
      <strong>{{ tx('preview') }}</strong>
      <p>{{ tx(draft.basis) }} · {{ rateLabel(draft.rate) }} / {{ draft.unit ? unitName(draft.unit) : '—' }}
        · {{ tx('periodValue', { from: draft.effectiveFrom || '—', to: draft.effectiveTo || '—' }) }}</p>
      <p v-if="editTarget?.source === 'COPIED_FROM_PAYROLL'">{{ tx('flatRateEdit') }}</p>
    </div>
    <template #footer>
      <CompatButton :disabled="saving" @click="editorOpen = false">{{ tx('cancel') }}</CompatButton>
      <CompatButton type="primary" :loading="saving" :disabled="!formValid || loadingOptions" @click="save">{{ tx('save') }}</CompatButton>
    </template>
  </CompatDialog>

  <CompatDialog v-model="revokeOpen" :title="tx('revokeFor', { name: revokeTarget?.name ?? '' })"
    width="min(520px, 95vw)" :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
    <CompatAlert v-if="actionError" :title="actionError" type="error" :closable="false" show-icon />
    <p>{{ tx('revokeDate', { date: businessDate }) }}</p>
    <CompatForm label-position="top" :disabled="saving">
      <CompatFormItem :label="tx('reason')" required>
        <CompatSelect v-model="reason">
          <CompatOption v-for="option in revocationReasons" :key="option" :label="tx(option)" :value="option" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem v-if="reason === 'OTHER'" :label="tx('detail')" required>
        <CompatInput v-model="detail" type="textarea" maxlength="500" show-word-limit />
      </CompatFormItem>
    </CompatForm>
    <template #footer>
      <CompatButton :disabled="saving" @click="revokeOpen = false">{{ tx('cancel') }}</CompatButton>
      <CompatButton type="danger" :loading="saving" :disabled="!reason || (reason === 'OTHER' && !detail.trim())" @click="revoke">
        {{ tx('revoke') }}
      </CompatButton>
    </template>
  </CompatDialog>

  <CompatDialog v-model="copyOpen" :title="tx('copy')" width="min(520px, 95vw)"
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
    <CompatAlert v-if="actionError" :title="actionError" type="error" :closable="false" show-icon />
    <p>{{ tx('copyConfirmation') }}</p>
    <template #footer>
      <CompatButton :disabled="saving" @click="copyOpen = false">{{ tx('cancel') }}</CompatButton>
      <CompatButton type="primary" :loading="saving" @click="copy">{{ tx('confirmCopy') }}</CompatButton>
    </template>
  </CompatDialog>
</template>

<style scoped>
.rule-toolbar, .rule-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.rule-toolbar { justify-content: space-between; }
.rule-toolbar h2 { margin: 0; font-size: 18px; }
.rule-actions .el-button { margin-left: 0; }
.rule-form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 16px; }
.rule-form :is(.el-select, .el-date-editor, .el-input-number) { width: 100%; }
.rule-preview { padding: 12px; background: var(--el-fill-color-light); border-radius: 6px; }
.rule-preview p { margin: 4px 0 0; }
.rule-id { overflow-wrap: anywhere; }
.rule-pagination { margin-top: 16px; }
@media (max-width: 600px) {
  .rule-form { grid-template-columns: 1fr; }
}
</style>
