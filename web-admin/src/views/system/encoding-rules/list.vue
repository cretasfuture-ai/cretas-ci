<script setup lang="ts">
/**
 * 编码规则字典管理 (encoding_rules)
 * audit P1 fix: 后端 /encoding-rules 全 CRUD 齐全, 前端零页面.
 * 控制销售订单/采购订单/生产计划编号格式 (前缀/日期/序号位数), 之前只能 SQL 改.
 */
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { get, post, put, del } from '@/api/request';
import {
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatSelect,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import type { TableRow } from '@/types/api';
import { ENTITY_TYPE_LABELS, SYSTEM_NUMBERED_NOTE, isSystemNumbered, selectableEntityTypes } from './encodingRuleTypes';

const authStore = useAuthStore();
const { notify, confirmBox } = useSystemFeedback();
const factoryId = computed(() => authStore.factoryId);

const loading = ref(false);
const tableData = ref<TableRow[]>([]);

onMounted(loadData);

async function loadData() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await get(`/${factoryId.value}/encoding-rules`);
    if (res.success && res.data) {
      tableData.value = res.data.content || res.data || [];
    }
  } catch (e) { console.error(e); }
  finally { loading.value = false; }
}

const dialogVisible = ref(false);
const editingId = ref<string | null>(null);
const form = ref({
  entityType: 'SALES_ORDER',
  ruleName: '',
  ruleDescription: '',
  encodingPattern: '{PREFIX}-{YYYY}{MM}{DD}-{SEQ:4}',
  prefix: '',
  dateFormat: 'yyyyMMdd',
  separator: '-',
  sequenceLength: 4,
  resetCycle: 'DAILY',
  includeFactoryCode: true,
  enabled: true,
});
const dialogTitle = computed(() => (editingId.value ? '编辑编码规则' : '新建编码规则'));
const submitting = ref(false);

// 常用 pattern 模板
const patternTemplates = [
  { label: 'PREFIX-日期-序号 (SO-20260429-0001)', value: '{PREFIX}-{YYYY}{MM}{DD}-{SEQ:4}' },
  { label: 'PREFIX-年月-序号 (SO-202604-0001)', value: '{PREFIX}-{YYYY}{MM}-{SEQ:4}' },
  { label: 'PREFIX-工厂-日期-序号', value: '{PREFIX}-{FACTORY}-{YYYY}{MM}{DD}-{SEQ:4}' },
  { label: 'PREFIX-序号 (无日期, SO-000001)', value: '{PREFIX}-{SEQ:6}' },
];

function applyTemplate(tpl: string) {
  form.value.encodingPattern = tpl;
}

function openCreate() {
  editingId.value = null;
  form.value = {
    entityType: 'SALES_ORDER',
    ruleName: '',
    ruleDescription: '',
    encodingPattern: '{PREFIX}-{YYYY}{MM}{DD}-{SEQ:4}',
    prefix: '',
    dateFormat: 'yyyyMMdd',
    separator: '-',
    sequenceLength: 4,
    resetCycle: 'DAILY',
    includeFactoryCode: true,
    enabled: true,
  };
  dialogVisible.value = true;
}

function openEdit(row: TableRow) {
  editingId.value = String(row.id || '');
  form.value = {
    entityType: String(row.entityType || 'SALES_ORDER'),
    ruleName: String(row.ruleName || ''),
    ruleDescription: String(row.ruleDescription || ''),
    encodingPattern: String(row.encodingPattern || '{PREFIX}-{YYYY}{MM}{DD}-{SEQ:4}'),
    prefix: String(row.prefix || ''),
    dateFormat: String(row.dateFormat || 'yyyyMMdd'),
    separator: String(row.separator || '-'),
    sequenceLength: Number(row.sequenceLength || 4),
    resetCycle: String(row.resetCycle || 'DAILY'),
    includeFactoryCode: row.includeFactoryCode !== false,
    enabled: row.enabled !== false,
  };
  dialogVisible.value = true;
}

async function handleSave() {
  if (!form.value.ruleName) return notify.warning('请填写规则名称');
  if (!form.value.encodingPattern) return notify.warning('请填写编码模板 (如 {PREFIX}-{YYYY}{MM}{DD}-{SEQ:4})');
  submitting.value = true;
  try {
    if (editingId.value) {
      const res = await put(`/${factoryId.value}/encoding-rules/${editingId.value}`, form.value);
      if (res.success) notify.success('更新成功');
    } else {
      const res = await post(`/${factoryId.value}/encoding-rules`, form.value);
      if (res.success) notify.success('创建成功');
    }
    dialogVisible.value = false;
    loadData();
  } catch (e) { console.error(e); }
  finally { submitting.value = false; }
}

async function handleDelete(row: TableRow) {
  try {
    await confirmBox(`确定删除规则「${row.ruleName}」?`, '删除确认', { type: 'warning' });
    const res = await del(`/${factoryId.value}/encoding-rules/${row.id}`);
    if (res.success) { notify.success('删除成功'); loadData(); }
  } catch { /* cancel */ }
}

const entityTypeMap = ENTITY_TYPE_LABELS;
// 新建只给可配置的类型 (质检记录由系统自动编号, 不在其中); 编辑时类型锁定, 保留原值的显示
const entityTypeOptions = computed(() => editingId.value
  ? Object.entries(ENTITY_TYPE_LABELS).map(([value, label]) => ({ value, label }))
  : selectableEntityTypes());
</script>

<template>
  <div class="page-wrapper">
    <UCard>
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">编码规则字典</span>
            <span class="data-count">控制各业务单据编号格式 (前缀+日期+序号)</span>
          </div>
          <div class="header-right">
            <CompatButton icon="i-lucide-refresh-cw" @click="loadData">刷新</CompatButton>
            <CompatButton type="primary" icon="i-lucide-plus" @click="openCreate">新建规则</CompatButton>
          </div>
        </div>
      </template>

      <CompatTable :loading="loading" :data="tableData" stripe>
        <CompatTableColumn label="单据类型" width="140">
          <template #default="{ row }">
            {{ entityTypeMap[row.entityType] || row.entityType }}
            <CompatTag v-if="isSystemNumbered(row.entityType)" type="info" size="small">{{ SYSTEM_NUMBERED_NOTE }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="ruleName" label="规则名称" min-width="160" />
        <CompatTableColumn prop="prefix" label="前缀" width="100" />
        <CompatTableColumn prop="dateFormat" label="日期格式" width="120" />
        <CompatTableColumn prop="sequenceLength" label="序号位数" width="100" align="center" />
        <CompatTableColumn prop="resetCycle" label="重置周期" width="100" />
        <CompatTableColumn label="状态" width="80">
          <template #default="{ row }">
            <CompatTag v-if="row.enabled" type="success" size="small">启用</CompatTag>
            <CompatTag v-else type="info" size="small">停用</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <CompatButton link type="primary" icon="i-lucide-pencil" @click="openEdit(row)">编辑</CompatButton>
            <CompatButton link type="danger" icon="i-lucide-trash" @click="handleDelete(row)">删除</CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <CompatDialog v-model="dialogVisible" :title="dialogTitle" width="600px" destroy-on-close>
      <CompatForm :model="form" label-width="100px">
        <CompatFormItem label="单据类型" required>
          <CompatSelect v-model="form.entityType" style="width: 100%" :disabled="!!editingId">
            <CompatOption v-for="t in entityTypeOptions" :key="t.value" :label="`${t.label} (${t.value})`" :value="t.value" />
          </CompatSelect>
          <div v-if="isSystemNumbered(form.entityType)" class="system-numbered-note">
            质检记录{{ SYSTEM_NUMBERED_NOTE }}：编号按工厂按天自动生成（QI-日期-序号），无需在这里配置。
          </div>
          <div v-else class="system-numbered-note">质检记录由系统自动编号（QI-日期-序号），不在可配置类型中。</div>
        </CompatFormItem>
        <CompatFormItem label="规则名称" required>
          <CompatInput v-model="form.ruleName" placeholder="如 销售订单编号规则" />
        </CompatFormItem>
        <CompatFormItem label="编码模板" required>
          <CompatInput v-model="form.encodingPattern" placeholder="如 {PREFIX}-{YYYY}{MM}{DD}-{SEQ:4}" />
          <div style="margin-top: 6px; font-size: 12px; color: var(--cs-muted); line-height: 1.6">
            占位符: <code>{PREFIX}</code> 前缀 / <code>{FACTORY}</code> 工厂码 /
            <code>{YYYY}{MM}{DD}</code> 日期 / <code>{SEQ:4}</code> 4位序号
          </div>
          <div style="margin-top: 8px;">
            <span style="font-size: 12px; color: var(--cs-muted); margin-right: 8px">常用模板:</span>
            <CompatButton
              v-for="t in patternTemplates"
              :key="t.value"
              size="small"
              link
              type="primary"
              @click="applyTemplate(t.value)"
            >{{ t.label }}</CompatButton>
          </div>
        </CompatFormItem>
        <CompatFormItem label="前缀">
          <CompatInput v-model="form.prefix" placeholder="如 SO / PO / PP" />
        </CompatFormItem>
        <CompatFormItem label="日期格式">
          <CompatSelect v-model="form.dateFormat" style="width: 100%">
            <CompatOption label="yyyyMMdd (20260429)" value="yyyyMMdd" />
            <CompatOption label="yyyyMM (202604)" value="yyyyMM" />
            <CompatOption label="yyMMdd (260429)" value="yyMMdd" />
            <CompatOption label="无日期" value="" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="分隔符">
          <CompatInput v-model="form.separator" placeholder="-" maxlength="3" />
        </CompatFormItem>
        <CompatFormItem label="序号位数">
          <CompatInputNumber
            :model-value="form.sequenceLength"
            :min="1"
            :max="10"
            style="width: 100%"
            @update:model-value="form.sequenceLength = $event ?? 4"
          />
        </CompatFormItem>
        <CompatFormItem label="重置周期">
          <CompatSelect v-model="form.resetCycle" style="width: 100%">
            <CompatOption label="每天 (DAILY)" value="DAILY" />
            <CompatOption label="每月 (MONTHLY)" value="MONTHLY" />
            <CompatOption label="每年 (YEARLY)" value="YEARLY" />
            <CompatOption label="不重置 (NONE)" value="NONE" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="启用状态">
          <CompatSwitch v-model="form.enabled" />
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="form.ruleDescription" type="textarea" :rows="2" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="submitting" @click="handleSave">保存</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<style scoped>
.system-numbered-note { margin-top: 6px; font-size: 12px; line-height: 1.6; color: var(--cs-muted); }
.page-wrapper { padding: 20px; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.header-left { display: flex; align-items: baseline; gap: 12px; }
.page-title { font-size: 18px; font-weight: 600; }
.data-count { font-size: 13px; color: var(--cs-muted); }
</style>
