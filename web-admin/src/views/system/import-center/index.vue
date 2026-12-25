<template>
  <div class="import-center-page">
    <div class="page-header">
      <h2>导入中心</h2>
      <div class="header-actions">
        <CompatButton icon="i-lucide-plus" @click="openCreate">新建规则</CompatButton>
        <CompatButton type="primary" icon="i-lucide-upload" @click="openUniversalUpload">通用上传</CompatButton>
      </div>
    </div>

    <!-- Rules table -->
    <UCard class="filter-card">
      <template #header><strong>导入规则列表</strong></template>
      <CompatTable :data="rules" stripe :loading="loadingRules" border>
        <CompatTableColumn prop="id" label="ID" width="80" />
        <CompatTableColumn prop="ruleName" label="规则名" min-width="180" />
        <CompatTableColumn prop="moduleCode" label="模块" width="140" />
        <CompatTableColumn prop="targetEntity" label="目标 Entity" min-width="220">
          <template #default="{ row }">
            <code class="muted">{{ shortClass(row.targetEntity) }}</code>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="dedupStrategy" label="去重" width="100">
          <template #default="{ row }">
            <CompatTag size="small" :type="row.dedupStrategy === 'ERROR' ? 'danger' : ''">{{ row.dedupStrategy }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="300" fixed="right">
          <template #default="{ row }">
            <div class="inline-flex items-center gap-1">
              <CompatButton size="small" type="primary" @click="openImportWizard(row)">导入</CompatButton>
              <CompatButton size="small" @click="openEdit(row)">编辑</CompatButton>
              <CompatButton size="small" type="danger" @click="onDelete(row)">删除</CompatButton>
            </div>
          </template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <!-- Recent jobs -->
    <UCard style="margin-top: 12px">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <strong>最近任务</strong>
          <CompatButton icon="i-lucide-refresh-cw" link @click="loadJobs">刷新</CompatButton>
        </div>
      </template>
      <CompatTable :data="jobs" stripe :loading="loadingJobs" border size="small">
        <CompatTableColumn prop="sourceFilename" label="文件" min-width="200" />
        <CompatTableColumn label="状态" width="120">
          <template #default="{ row }">
            <CompatTag :type="jobStatusType(row.status)" size="small">{{ row.status }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="totalRows" label="总" width="70" />
        <CompatTableColumn prop="validRows" label="通过" width="70" />
        <CompatTableColumn prop="errorRows" label="错误" width="70" />
        <CompatTableColumn prop="committedRows" label="已提交" width="80" />
        <CompatTableColumn prop="completedAt" label="完成时间" width="170">
          <template #default="{ row }">{{ formatTime(row.completedAt) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="160">
          <template #default="{ row }">
            <CompatButton
              v-if="row.status === 'DRYRUN_DONE' && (row.errorRows ?? 0) === 0"
              size="small"
              type="primary"
              @click="onCommit(row)"
            >提交</CompatButton>
            <CompatButton
              v-if="row.errors && row.errors.length > 0"
              size="small"
              link
              @click="showErrors(row)"
            >查看错误</CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <!-- Universal upload classifier -->
    <CompatDialog v-model="uploadClassifierOpen" title="选择导入文件类型" width="560px" destroy-on-close>
      <CompatRadioGroup v-model="uploadTarget" class="upload-type-list">
        <label
          class="upload-type-option"
          :class="{ active: uploadTarget === 'genericImportRule' }"
        >
          <CompatRadio value="genericImportRule">按系统导入规则处理</CompatRadio>
          <span>选择已配置的工厂导入规则，继续执行校验和提交。</span>
        </label>
        <label
          class="upload-type-option"
          :class="{ active: uploadTarget === 'genericImportRule' }"
        >
          <CompatRadio value="genericImportRule">
            按系统导入规则处理
          </CompatRadio>
          <span>选择已配置的导入规则，继续执行 dryrun 校验和提交。</span>
        </label>
      </CompatRadioGroup>

      <CompatForm v-if="uploadTarget === 'genericImportRule'" label-width="90px" style="margin-top: 16px">
        <CompatFormItem label="导入规则">
          <CompatSelect
            v-model="genericRuleId"
            placeholder="请选择导入规则"
            filterable
            style="width: 100%"
            :disabled="selectableRules.length === 0"
          >
            <CompatOption
              v-for="rule in selectableRules"
              :key="rule.id"
              :label="`${rule.ruleName} (${rule.moduleCode})`"
              :value="rule.id"
            />
          </CompatSelect>
          <div v-if="selectableRules.length === 0" class="select-hint">
            当前没有可用导入规则，请先新建规则。
          </div>
        </CompatFormItem>
      </CompatForm>

      <template #footer>
        <CompatButton @click="uploadClassifierOpen = false">取消</CompatButton>
        <CompatButton
          type="primary"
          :disabled="uploadTarget === 'genericImportRule' && !selectedGenericRule"
          @click="continueUniversalUpload"
        >
          下一步
        </CompatButton>
      </template>
    </CompatDialog>

    <!-- Wizard -->
    <CompatDialog v-model="wizardOpen" :title="'导入: ' + (wizardRule?.ruleName || '')" width="780px" destroy-on-close>
      <CompatSteps :active="wizardStep" finish-status="success" simple style="margin-bottom: 18px">
        <CompatStep title="上传 Excel" />
        <CompatStep title="dryrun 校验" />
        <CompatStep title="确认提交" />
      </CompatSteps>

      <div v-if="wizardStep === 0">
        <CompatAlert type="info" :closable="false" style="margin-bottom: 12px">
          <p>请上传 .xlsx Excel 文件. 表头将按规则 mapping 匹配 entity 字段:</p>
          <ul style="margin: 8px 0; padding-left: 18px">
            <li v-for="(m, i) in wizardRule?.mapping || []" :key="i">
              <code>{{ m.excelCol }}</code> → <code>{{ m.entityField }}</code>
              <span v-if="m.validator" class="muted">({{ m.validator }})</span>
            </li>
          </ul>
        </CompatAlert>
        <UFileUpload
          :model-value="selectedFile"
          accept=".xlsx,.xls"
          :multiple="false"
          :dropzone="true"
          :file-image="false"
          file-icon="i-lucide-file-spreadsheet"
          icon="i-lucide-cloud-upload"
          position="outside"
          layout="list"
          class="w-full"
          @update:model-value="onFileSelected"
        >
          <template #label>拖拽 Excel 或 <em>点击上传</em></template>
        </UFileUpload>
      </div>

      <div v-else-if="wizardStep === 1">
        <CompatDescriptions :column="3" border>
          <CompatDescriptionsItem label="总行数">{{ wizardJob?.totalRows }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="通过校验">
            <CompatTag type="success">{{ wizardJob?.validRows }}</CompatTag>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="错误行数">
            <CompatTag :type="(wizardJob?.errorRows ?? 0) > 0 ? 'danger' : 'success'">
              {{ wizardJob?.errorRows }}
            </CompatTag>
          </CompatDescriptionsItem>
        </CompatDescriptions>
        <div v-if="wizardJob?.errors && wizardJob.errors.length" style="margin-top: 12px">
          <h4>校验错误明细</h4>
          <CompatTable :data="wizardJob.errors" border size="small" max-height="280">
            <CompatTableColumn prop="row" label="行号" width="80" />
            <CompatTableColumn prop="col" label="列" width="150" />
            <CompatTableColumn prop="msg" label="错误信息" />
          </CompatTable>
        </div>
      </div>

      <div v-else-if="wizardStep === 2">
        <CompatAlert
          v-if="wizardJob?.status === 'COMMITTED'"
          type="success"
          :title="`成功导入 ${wizardJob.committedRows} 行`"
          :closable="false"
        />
        <CompatAlert
          v-else-if="wizardJob?.status === 'FAILED'"
          type="error"
          :title="`部分失败 — ${wizardJob.committedRows} 成功 / ${wizardJob.errorRows ?? 0} 失败`"
          :closable="false"
        />
        <CompatAlert
          v-else
          type="info"
          title="处理中..."
          :closable="false"
        />
      </div>

      <template #footer>
        <CompatButton @click="wizardOpen = false">关闭</CompatButton>
        <CompatButton
          v-if="wizardStep === 0"
          type="primary"
          :disabled="!selectedFile"
          :loading="dryrunning"
          @click="onDryrun"
        >下一步: 校验</CompatButton>
        <CompatButton
          v-if="wizardStep === 1"
          type="primary"
          :disabled="(wizardJob?.errorRows ?? 0) > 0"
          :loading="committing"
          @click="onCommitWizard"
        >提交</CompatButton>
      </template>
    </CompatDialog>

    <!-- Rule editor (simplified) -->
    <CompatDialog v-model="editorOpen" :title="editorTitle" width="720px" destroy-on-close>
      <CompatForm :model="form" label-width="120px" :rules="formRules" ref="formRef">
        <CompatFormItem label="规则名" prop="ruleName">
          <CompatInput v-model="form.ruleName" />
        </CompatFormItem>
        <CompatFormItem label="模块代码" prop="moduleCode">
          <CompatInput v-model="form.moduleCode" />
        </CompatFormItem>
        <CompatFormItem label="目标 Entity" prop="targetEntity">
          <CompatInput v-model="form.targetEntity" placeholder="com.cretas.aims.entity.Customer" />
        </CompatFormItem>
        <CompatFormItem label="去重策略">
          <CompatRadioGroup v-model="form.dedupStrategy">
            <CompatRadio value="ERROR">报错</CompatRadio>
            <CompatRadio value="SKIP">跳过</CompatRadio>
            <CompatRadio value="UPDATE">更新</CompatRadio>
          </CompatRadioGroup>
        </CompatFormItem>
        <CompatFormItem label="去重字段">
          <CompatInput v-model="form.dedupKeyField" placeholder="entityField 名称 (可空)" />
        </CompatFormItem>
        <CompatFormItem label="字段映射 (JSON)" prop="mappingJson">
          <CompatInput
            v-model="form.mappingJson"
            type="textarea"
            :rows="8"
            placeholder='[{"excelCol":"客户名","entityField":"name","validator":"required|maxLength:100"}]'
          />
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="form.description" type="textarea" :rows="2" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="editorOpen = false">取消</CompatButton>
        <CompatButton type="primary" :loading="saving" @click="onSave">{{ form.id ? '保存' : '创建' }}</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import {
  CompatAlert,
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatRadio,
  CompatRadioGroup,
  CompatSelect,
  CompatStep,
  CompatSteps,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  type CompatFormInstance,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import { useAuthStore } from '@/store/modules/auth';
import { importRuleApi, type ImportRule, type ImportJob } from '@/api/dataCenter';

type LocalUploadFile = { raw?: File; name: string; size?: number };

const authStore = useAuthStore();
const router = useRouter();
const { notify, confirmBox, alertBox } = useSystemFeedback();
const factoryId = computed(() => authStore.factoryId);

const rules = ref<ImportRule[]>([]);
const loadingRules = ref(false);
const jobs = ref<ImportJob[]>([]);
const loadingJobs = ref(false);

type UniversalUploadTarget = 'genericImportRule';

const uploadClassifierOpen = ref(false);
const uploadTarget = ref<UniversalUploadTarget>('genericImportRule');
const genericRuleId = ref<number | null>(null);
const selectableRules = computed(() =>
  rules.value.filter((rule): rule is ImportRule & { id: number } => typeof rule.id === 'number'),
);
const selectedGenericRule = computed<ImportRule | null>(
  () => selectableRules.value.find((rule) => rule.id === genericRuleId.value) || null,
);

// Editor
const editorOpen = ref(false);
const editorTitle = ref('');
const saving = ref(false);
const formRef = ref<CompatFormInstance>();
const form = ref({
  id: undefined as number | undefined,
  ruleName: '',
  moduleCode: '',
  targetEntity: '',
  dedupStrategy: 'ERROR' as 'SKIP' | 'UPDATE' | 'ERROR',
  dedupKeyField: '',
  mappingJson: '',
  description: '',
});
const formRules = {
  ruleName: [{ required: true, message: '请填写规则名', trigger: 'blur' }],
  moduleCode: [{ required: true, message: '请填写模块代码', trigger: 'blur' }],
  targetEntity: [{ required: true, message: '请填写 Entity 类名', trigger: 'blur' }],
  mappingJson: [{ required: true, message: '请填写字段映射', trigger: 'blur' }],
};

// Wizard
const wizardOpen = ref(false);
const wizardStep = ref(0);
const wizardRule = ref<ImportRule | null>(null);
const wizardJob = ref<ImportJob | null>(null);
const selectedFile = ref<File | null>(null);
const dryrunning = ref(false);
const committing = ref(false);

async function loadRules() {
  if (!factoryId.value) return;
  loadingRules.value = true;
  try {
    const resp = await importRuleApi.list(factoryId.value);
    rules.value = resp.data?.content || [];
  } catch (e) {
    console.error('[ImportCenter] loadRules', e);
    notify.error('加载规则失败');
  } finally {
    loadingRules.value = false;
  }
}

async function loadJobs() {
  if (!factoryId.value) return;
  loadingJobs.value = true;
  try {
    const resp = await importRuleApi.listJobs(factoryId.value);
    jobs.value = resp.data?.content || [];
  } catch (e) {
    console.error('[ImportCenter] loadJobs', e);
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
    dedupStrategy: 'ERROR',
    dedupKeyField: '',
    mappingJson: '',
    description: '',
  };
  editorTitle.value = '新建导入规则';
  editorOpen.value = true;
}

function openUniversalUpload() {
  uploadTarget.value = 'genericImportRule';
  genericRuleId.value = null;
  uploadClassifierOpen.value = true;
}

function continueUniversalUpload() {
  if (!selectedGenericRule.value) {
    notify.warning('请先选择一个导入规则');
    return;
  }

  uploadClassifierOpen.value = false;
  openImportWizard(selectedGenericRule.value);
}

function openEdit(rule: ImportRule) {
  form.value = {
    id: rule.id,
    ruleName: rule.ruleName,
    moduleCode: rule.moduleCode,
    targetEntity: rule.targetEntity,
    dedupStrategy: rule.dedupStrategy,
    dedupKeyField: rule.dedupKeyField || '',
    mappingJson: JSON.stringify(rule.mapping, null, 2),
    description: rule.description || '',
  };
  editorTitle.value = `编辑规则 #${rule.id}`;
  editorOpen.value = true;
}

async function onSave() {
  if (!formRef.value) return;
  const valid = await formRef.value.validate().catch(() => false);
  if (!valid) return;
  let mapping: Array<{ excelCol: string; entityField: string; validator?: string }>;
  try {
    mapping = JSON.parse(form.value.mappingJson);
    if (!Array.isArray(mapping) || mapping.length === 0) {
      throw new Error('mapping 必须是非空数组');
    }
  } catch (e) {
    notify.error('mapping JSON 解析失败: ' + (e as Error).message);
    return;
  }
  saving.value = true;
  try {
    const payload = {
      factoryId: factoryId.value,
      ruleName: form.value.ruleName,
      moduleCode: form.value.moduleCode,
      targetEntity: form.value.targetEntity,
      dedupStrategy: form.value.dedupStrategy,
      dedupKeyField: form.value.dedupKeyField || undefined,
      mapping,
      description: form.value.description || undefined,
    };
    if (form.value.id) {
      await importRuleApi.update(factoryId.value, form.value.id, payload);
      notify.success('规则已更新');
    } else {
      await importRuleApi.create(factoryId.value, payload);
      notify.success('规则已创建');
    }
    editorOpen.value = false;
    loadRules();
  } catch (e) {
    console.error('[ImportCenter] save', e);
  } finally {
    saving.value = false;
  }
}

async function onDelete(rule: ImportRule) {
  try {
    await confirmBox(`确定删除规则 "${rule.ruleName}"?`, '删除确认', { type: 'warning' });
  } catch {
    return;
  }
  try {
    await importRuleApi.delete(factoryId.value, rule.id!);
    notify.success('已删除');
    loadRules();
  } catch (e) {
    console.error('[ImportCenter] delete', e);
  }
}

function openImportWizard(rule: ImportRule) {
  wizardRule.value = rule;
  wizardStep.value = 0;
  wizardJob.value = null;
  selectedFile.value = null;
  wizardOpen.value = true;
}

function onFileSelected(file: File | LocalUploadFile | null | undefined) {
  if (!file) {
    selectedFile.value = null;
    return;
  }
  selectedFile.value = file instanceof File ? file : (file.raw || null);
}

async function onDryrun() {
  if (!wizardRule.value || !selectedFile.value) return;
  dryrunning.value = true;
  try {
    const resp = await importRuleApi.dryrun(factoryId.value, wizardRule.value.id!, selectedFile.value);
    wizardJob.value = resp.data || null;
    wizardStep.value = 1;
    loadJobs();
  } catch (e) {
    console.error('[ImportCenter] dryrun', e);
  } finally {
    dryrunning.value = false;
  }
}

async function onCommitWizard() {
  if (!wizardJob.value) return;
  committing.value = true;
  try {
    const resp = await importRuleApi.commit(factoryId.value, wizardJob.value.id);
    wizardJob.value = resp.data || null;
    wizardStep.value = 2;
    loadJobs();
  } catch (e) {
    console.error('[ImportCenter] commit', e);
  } finally {
    committing.value = false;
  }
}

async function onCommit(job: ImportJob) {
  try {
    await confirmBox(`确认提交 ${job.validRows} 行数据?`, '提交确认', { type: 'warning' });
  } catch {
    return;
  }
  try {
    await importRuleApi.commit(factoryId.value, job.id);
    notify.success('提交成功');
    loadJobs();
  } catch (e) {
    console.error('[ImportCenter] commit', e);
  }
}

function showErrors(job: ImportJob) {
  alertBox(
    job.errors?.map((e) => `行 ${e.row} - ${e.col}: ${e.msg}`).join('\n') || '无错误明细',
    `Job ${job.id} 错误明细`,
    { customStyle: { whiteSpace: 'pre-wrap', maxHeight: '500px', overflow: 'auto' } }
  );
}

function jobStatusType(s: string): 'success' | 'warning' | 'danger' | 'info' | '' {
  switch (s) {
    case 'COMMITTED': return 'success';
    case 'DRYRUN_DONE': return 'warning';
    case 'FAILED': return 'danger';
    default: return 'info';
  }
}

function shortClass(fqn: string): string {
  if (!fqn) return '';
  const dot = fqn.lastIndexOf('.');
  return dot < 0 ? fqn : fqn.substring(dot + 1);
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
.import-center-page { padding: 16px; }
.page-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.page-header h2 { margin: 0; font-size: 18px; }
.header-actions { display: flex; gap: 8px; align-items: center; }
.muted { color: var(--cs-muted); font-size: 12px; }
.upload-type-list { display: flex; flex-direction: column; align-items: stretch; gap: 10px; width: 100%; }
.upload-type-option {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px;
  border: 1px solid var(--cs-border);
  border-radius: 6px;
  cursor: pointer;
}
.upload-type-option.active { border-color: var(--cs-primary); background: var(--cs-primary-soft); }
.upload-type-option span { padding-left: 24px; color: var(--cs-muted); font-size: 12px; line-height: 1.5; }
.select-hint { margin-top: 6px; color: var(--cs-warning); font-size: 12px; }
</style>
