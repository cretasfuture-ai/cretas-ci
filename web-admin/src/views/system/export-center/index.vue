<template>
  <div class="export-center-page">
    <div class="page-header">
      <h2>{{ t('common.exportCenter.title') }}</h2>
      <CompatButton type="primary" icon="i-lucide-plus" @click="openCreate">{{ t('common.exportCenter.newRule') }}</CompatButton>
    </div>

    <!-- Filter row -->
    <UCard class="filter-card">
      <CompatForm :inline="true" @submit.prevent>
        <CompatFormItem :label="t('common.exportCenter.module')">
          <CompatInput v-model="moduleCodeFilter" :placeholder="t('common.exportCenter.modulePlaceholder')" clearable style="width: 200px" />
        </CompatFormItem>
        <CompatFormItem>
          <CompatButton type="primary" @click="loadRules">{{ t('common.exportCenter.query') }}</CompatButton>
          <CompatButton @click="moduleCodeFilter = ''; loadRules()">{{ t('common.exportCenter.reset') }}</CompatButton>
        </CompatFormItem>
      </CompatForm>
    </UCard>

    <!-- Rules table -->
    <UCard style="margin-top: 12px">
      <template #header><strong>{{ t('common.exportCenter.rulesList') }}</strong></template>
      <CompatTable :data="rules" stripe :loading="loadingRules" border>
        <CompatTableColumn prop="id" label="ID" width="80" />
        <CompatTableColumn prop="ruleName" :label="t('common.exportCenter.ruleName')" min-width="180" />
        <CompatTableColumn prop="moduleCode" :label="t('common.exportCenter.module')" width="140" />
        <CompatTableColumn prop="targetEntity" :label="t('common.exportCenter.targetEntity')" min-width="220">
          <template #default="{ row }">
            <code class="muted">{{ shortClass(row.targetEntity) }}</code>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="format" :label="t('common.exportCenter.format')" width="80" />
        <CompatTableColumn :label="t('common.exportCenter.mode')" width="90">
          <template #default="{ row }">
            <CompatTag :type="row.isAsync ? 'warning' : ''" size="small">
              {{ row.isAsync ? 'ASYNC' : 'SYNC' }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn :label="t('common.exportCenter.actions')" width="260" fixed="right">
          <template #default="{ row }">
            <div class="inline-flex items-center gap-1">
              <CompatButton size="small" type="primary" @click="onRun(row)">{{ t('common.exportCenter.run') }}</CompatButton>
              <CompatButton size="small" @click="openEdit(row)">{{ t('common.exportCenter.edit') }}</CompatButton>
              <CompatButton size="small" type="danger" @click="onDelete(row)">{{ t('common.exportCenter.delete') }}</CompatButton>
            </div>
          </template>
        </CompatTableColumn>
      </CompatTable>
      <CompatPagination
        v-model:current-page="rulePageNum"
        v-model:page-size="rulePageSize"
        :total="ruleTotal"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next"
        style="margin-top: 12px; justify-content: flex-end"
        @current-change="loadRules"
        @size-change="loadRules"
      />
    </UCard>

    <!-- Recent jobs -->
    <UCard style="margin-top: 12px">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <strong>{{ t('common.exportCenter.recentJobs') }}</strong>
          <CompatButton icon="i-lucide-refresh-cw" link @click="loadJobs">{{ t('common.exportCenter.refresh') }}</CompatButton>
        </div>
      </template>
      <CompatTable :data="jobs" stripe :loading="loadingJobs" border size="small">
        <CompatTableColumn prop="id" label="Job ID" width="280">
          <template #default="{ row }"><code>{{ row.id }}</code></template>
        </CompatTableColumn>
        <CompatTableColumn prop="ruleId" :label="t('common.exportCenter.ruleId')" width="90" />
        <CompatTableColumn :label="t('common.exportCenter.status')" width="100">
          <template #default="{ row }">
            <CompatTag :type="jobStatusType(row.status)" size="small">{{ row.status }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="rowCount" :label="t('common.exportCenter.rowCount')" width="100" />
        <CompatTableColumn :label="t('common.exportCenter.fileSize')" width="120">
          <template #default="{ row }">{{ fmtSize(row.fileSizeBytes) }}</template>
        </CompatTableColumn>
        <CompatTableColumn prop="completedAt" :label="t('common.exportCenter.completedAt')" width="170">
          <template #default="{ row }">{{ formatTime(row.completedAt) }}</template>
        </CompatTableColumn>
        <CompatTableColumn :label="t('common.exportCenter.actions')" width="120">
          <template #default="{ row }">
            <CompatButton
              v-if="row.status === 'SUCCESS'"
              size="small"
              type="primary"
              @click="onDownload(row)"
            >{{ t('common.exportCenter.download') }}</CompatButton>
            <span v-else-if="row.status === 'FAILED'" class="muted" :title="row.errorMessage">{{ t('common.exportCenter.failed') }}</span>
          </template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <!-- Rule editor dialog -->
    <CompatDialog v-model="editorOpen" :title="editorTitle" width="720px" destroy-on-close>
      <CompatForm :model="form" label-width="120px" :rules="formRules" ref="formRef">
        <CompatFormItem :label="t('common.exportCenter.ruleName')" prop="ruleName">
          <CompatInput v-model="form.ruleName" :placeholder="t('common.exportCenter.ruleNamePlaceholder')" />
        </CompatFormItem>
        <CompatFormItem :label="t('common.exportCenter.moduleCode')" prop="moduleCode">
          <CompatInput v-model="form.moduleCode" placeholder="CUSTOMER" />
        </CompatFormItem>
        <CompatFormItem :label="t('common.exportCenter.targetEntity')" prop="targetEntity">
          <CompatInput v-model="form.targetEntity" placeholder="com.cretas.aims.entity.Customer">
            <template #append>
              <CompatTooltip :content="t('common.exportCenter.entityTooltip')">
                <CompatIcon icon="i-lucide-circle-question-mark" />
              </CompatTooltip>
            </template>
          </CompatInput>
        </CompatFormItem>
        <CompatFormItem :label="t('common.exportCenter.format')">
          <CompatRadioGroup v-model="form.format">
            <CompatRadio value="XLSX">XLSX</CompatRadio>
            <CompatRadio value="CSV">CSV</CompatRadio>
            <CompatRadio value="PDF" disabled>PDF (TBD)</CompatRadio>
          </CompatRadioGroup>
        </CompatFormItem>
        <CompatFormItem :label="t('common.exportCenter.asyncMode')">
          <CompatSwitch v-model="form.isAsync" />
          <span class="muted" style="margin-left: 8px">{{ t('common.exportCenter.asyncHint') }}</span>
        </CompatFormItem>
        <CompatFormItem :label="t('common.exportCenter.columnsJson')" prop="columnsJson">
          <CompatInput
            v-model="form.columnsJson"
            type="textarea"
            :rows="6"
            :placeholder="t('common.exportCenter.columnsPlaceholder')"
          />
        </CompatFormItem>
        <CompatFormItem :label="t('common.exportCenter.filterExpression')">
          <CompatInput
            v-model="form.filterExpression"
            type="textarea"
            :rows="2"
            :placeholder="t('common.exportCenter.filterPlaceholder')"
          />
        </CompatFormItem>
        <CompatFormItem :label="t('common.exportCenter.description')">
          <CompatInput v-model="form.description" type="textarea" :rows="2" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="editorOpen = false">{{ t('common.exportCenter.cancel') }}</CompatButton>
        <CompatButton type="primary" :loading="saving" @click="onSave">{{ form.id ? t('common.exportCenter.save') : t('common.exportCenter.create') }}</CompatButton>
      </template>
    </CompatDialog>

    <!-- Run dialog (runtime params input) -->
    <CompatDialog v-model="runOpen" :title="t('common.exportCenter.runDialogTitle')" width="560px" destroy-on-close>
      <CompatAlert :title="t('common.exportCenter.runAlert', { name: runTarget?.ruleName })" type="info" :closable="false" style="margin-bottom: 12px" />
      <CompatForm label-width="120px">
        <CompatFormItem :label="t('common.exportCenter.paramsJson')">
          <CompatInput
            v-model="runtimeParamsJson"
            type="textarea"
            :rows="4"
            :placeholder="t('common.exportCenter.paramsPlaceholder')"
          />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="runOpen = false">{{ t('common.exportCenter.cancel') }}</CompatButton>
        <CompatButton type="primary" :loading="running" @click="confirmRun">{{ t('common.exportCenter.run') }}</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import {
  CompatAlert,
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatIcon,
  CompatInput,
  CompatPagination,
  CompatRadio,
  CompatRadioGroup,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  CompatTooltip,
  type CompatFormInstance,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import { useAuthStore } from '@/store/modules/auth';
import { exportRuleApi, type ExportRule, type ExportJob } from '@/api/dataCenter';

const authStore = useAuthStore();
const { t } = useI18n();
const { notify, confirmBox } = useSystemFeedback();
const factoryId = computed(() => authStore.factoryId);

const moduleCodeFilter = ref('');
const rules = ref<ExportRule[]>([]);
const ruleTotal = ref(0);
const rulePageNum = ref(1);
const rulePageSize = ref(20);
const loadingRules = ref(false);

const jobs = ref<ExportJob[]>([]);
const loadingJobs = ref(false);

const editorOpen = ref(false);
const editorTitle = ref('');
const saving = ref(false);
const formRef = ref<CompatFormInstance>();
const form = ref({
  id: undefined as number | undefined,
  ruleName: '',
  moduleCode: '',
  targetEntity: '',
  format: 'XLSX' as 'XLSX' | 'CSV' | 'PDF',
  isAsync: false,
  columnsJson: '',
  filterExpression: '',
  description: '',
});
const formRules = computed(() => ({
  ruleName: [{ required: true, message: t('common.exportCenter.ruleNameRequired'), trigger: 'blur' }],
  moduleCode: [{ required: true, message: t('common.exportCenter.moduleCodeRequired'), trigger: 'blur' }],
  targetEntity: [{ required: true, message: t('common.exportCenter.targetEntityRequired'), trigger: 'blur' }],
  columnsJson: [{ required: true, message: t('common.exportCenter.columnsRequired'), trigger: 'blur' }],
}));

const runOpen = ref(false);
const runTarget = ref<ExportRule | null>(null);
const runtimeParamsJson = ref('');
const running = ref(false);

async function loadRules() {
  if (!factoryId.value) return;
  loadingRules.value = true;
  try {
    const resp = await exportRuleApi.list(
      factoryId.value,
      moduleCodeFilter.value || undefined,
      rulePageNum.value - 1,
      rulePageSize.value
    );
    rules.value = resp.data?.content || [];
    ruleTotal.value = resp.data?.totalElements || 0;
  } catch (e) {
    console.error('[ExportCenter] loadRules', e);
    notify.error(t('common.exportCenter.loadRulesFailed'));
  } finally {
    loadingRules.value = false;
  }
}

async function loadJobs() {
  if (!factoryId.value) return;
  loadingJobs.value = true;
  try {
    const resp = await exportRuleApi.listJobs(factoryId.value, undefined, 0, 20);
    jobs.value = resp.data?.content || [];
  } catch (e) {
    console.error('[ExportCenter] loadJobs', e);
  } finally {
    loadingJobs.value = false;
  }
}

function openCreate() {
  form.value = {
    id: undefined,
    ruleName: '',
    moduleCode: '',
    targetEntity: '',
    format: 'XLSX',
    isAsync: false,
    columnsJson: '',
    filterExpression: '',
    description: '',
  };
  editorTitle.value = t('common.exportCenter.createRuleTitle');
  editorOpen.value = true;
}

function openEdit(rule: ExportRule) {
  form.value = {
    id: rule.id,
    ruleName: rule.ruleName,
    moduleCode: rule.moduleCode,
    targetEntity: rule.targetEntity,
    format: rule.format,
    isAsync: rule.isAsync,
    columnsJson: JSON.stringify(rule.columns, null, 2),
    filterExpression: rule.filterExpression || '',
    description: rule.description || '',
  };
  editorTitle.value = t('common.exportCenter.editRuleTitle', { id: rule.id });
  editorOpen.value = true;
}

async function onSave() {
  if (!formRef.value) return;
  const valid = await formRef.value.validate().catch(() => false);
  if (!valid) return;
  let columns: Array<{ field: string; header: string; width?: number }>;
  try {
    columns = JSON.parse(form.value.columnsJson);
    if (!Array.isArray(columns) || columns.length === 0) {
      throw new Error(t('common.exportCenter.minOneColumn'));
    }
  } catch (e) {
    notify.error(t('common.exportCenter.columnsParseError', { message: (e as Error).message }));
    return;
  }
  saving.value = true;
  try {
    const payload = {
      factoryId: factoryId.value,
      ruleName: form.value.ruleName,
      moduleCode: form.value.moduleCode,
      targetEntity: form.value.targetEntity,
      format: form.value.format,
      isAsync: form.value.isAsync,
      rowThreshold: 10000,
      columns,
      filterExpression: form.value.filterExpression || undefined,
      description: form.value.description || undefined,
    };
    if (form.value.id) {
      await exportRuleApi.update(factoryId.value, form.value.id, payload);
      notify.success(t('common.exportCenter.ruleUpdated'));
    } else {
      await exportRuleApi.create(factoryId.value, payload);
      notify.success(t('common.exportCenter.ruleCreated'));
    }
    editorOpen.value = false;
    loadRules();
  } catch (e) {
    console.error('[ExportCenter] save', e);
  } finally {
    saving.value = false;
  }
}

async function onDelete(rule: ExportRule) {
  try {
    await confirmBox(t('common.exportCenter.deleteConfirm', { name: rule.ruleName }), t('common.exportCenter.deleteTitle'), { type: 'warning' });
  } catch {
    return;
  }
  try {
    await exportRuleApi.delete(factoryId.value, rule.id!);
    notify.success(t('common.exportCenter.ruleDeleted'));
    loadRules();
  } catch (e) {
    console.error('[ExportCenter] delete', e);
  }
}

function onRun(rule: ExportRule) {
  runTarget.value = rule;
  runtimeParamsJson.value = '';
  runOpen.value = true;
}

async function confirmRun() {
  if (!runTarget.value) return;
  let runtimeParams: Record<string, unknown> | undefined;
  if (runtimeParamsJson.value.trim()) {
    try {
      runtimeParams = JSON.parse(runtimeParamsJson.value);
    } catch (e) {
      notify.error(t('common.exportCenter.paramsParseError', { message: (e as Error).message }));
      return;
    }
  }
  running.value = true;
  try {
    const resp = await exportRuleApi.run(factoryId.value, runTarget.value.id!, runtimeParams);
    const result = resp.data;
    if (result?.mode === 'SYNC' && result.fileBase64) {
      // Sync 模式: 直接 download base64
      const blob = base64ToBlob(result.fileBase64);
      triggerDownload(blob, result.filename || 'export.xlsx');
      notify.success(t('common.exportCenter.exportDone', { count: result.rowCount }));
    } else if (result?.mode === 'ASYNC') {
      notify.info(t('common.exportCenter.queuedInfo', { jobId: result.jobId }));
      loadJobs();
    }
    runOpen.value = false;
  } catch (e) {
    console.error('[ExportCenter] run', e);
  } finally {
    running.value = false;
  }
}

function onDownload(job: ExportJob) {
  const url = exportRuleApi.downloadUrl(factoryId.value, job.id);
  // 用 window.open 让 Bearer 由 interceptor 注入 — 但 <a href> 不会带 Authorization header.
  // 实际生产应该用 axios + responseType blob; 这里 v1 简化用 window.open.
  // TODO: switch to axios blob fetch for proper auth header.
  window.open(url, '_blank');
}

function base64ToBlob(b64: string): Blob {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return new Blob([bytes], { type: 'application/octet-stream' });
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function jobStatusType(s: string): 'success' | 'warning' | 'danger' | 'info' | '' {
  switch (s) {
    case 'SUCCESS': return 'success';
    case 'RUNNING': return 'warning';
    case 'FAILED': return 'danger';
    default: return 'info';
  }
}

function shortClass(fqn: string): string {
  if (!fqn) return '';
  const dot = fqn.lastIndexOf('.');
  return dot < 0 ? fqn : fqn.substring(dot + 1);
}

function fmtSize(n: number | null): string {
  if (n == null) return '—';
  if (n < 1024) return n + ' B';
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
  return (n / (1024 * 1024)).toFixed(2) + ' MB';
}

function formatTime(s: string | null): string {
  if (!s) return '—';
  return s.replace('T', ' ').replace(/\.\d+$/, '');
}

onMounted(() => {
  loadRules();
  loadJobs();
});
</script>

<style scoped>
.export-center-page { padding: 16px; }
.page-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.page-header h2 { margin: 0; font-size: 18px; }
.muted { color: var(--cs-muted); font-size: 12px; }
</style>
