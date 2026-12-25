<script setup lang="ts">
/**
 * AI 配额规则管理 (ai_quota_configs)
 * audit P1 fix: 后端 /ai-quota-configs 全 CRUD 齐全, 前端零页面.
 * 控制各类问题的 AI 调用配额 (问题类型 → 每周限额 / 单次成本), 之前只能 SQL 改.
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
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import type { TableRow } from '@/types/api';

const { notify, confirmBox } = useSystemFeedback();
const authStore = useAuthStore();
const factoryId = computed(() => authStore.factoryId);

const loading = ref(false);
const tableData = ref<TableRow[]>([]);

onMounted(loadData);

async function loadData() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await get(`/${factoryId.value}/ai-quota-configs`);
    if (res.success && res.data) {
      // 后端返回 { factoryConfigs, globalConfigs, total }, factory 配置 + 平台全局兜底
      const d = res.data;
      const factory = Array.isArray(d.factoryConfigs) ? d.factoryConfigs : [];
      const global = Array.isArray(d.globalConfigs) ? d.globalConfigs : [];
      // 兼容多种格式: factoryConfigs / content / 直接 array
      tableData.value = factory.length || global.length
        ? [...factory, ...global.map((g: TableRow) => ({ ...g, _isGlobal: true }))]
        : (Array.isArray(d) ? d : (d.content || []));
    }
  } catch (e) { console.error(e); }
  finally { loading.value = false; }
}

const dialogVisible = ref(false);
const editingId = ref<string | null>(null);
const form = ref({
  questionType: '',
  quotaCost: 1,
  weeklyLimit: 100,
  description: '',
  priority: 0,
  enabled: true,
});
const dialogTitle = computed(() => (editingId.value ? '编辑配额规则' : '新建配额规则'));
const submitting = ref(false);

function openCreate() {
  editingId.value = null;
  form.value = { questionType: '', quotaCost: 1, weeklyLimit: 100, description: '', priority: 0, enabled: true };
  dialogVisible.value = true;
}

function openEdit(row: TableRow) {
  editingId.value = String(row.id || '');
  form.value = {
    questionType: String(row.questionType || ''),
    quotaCost: Number(row.quotaCost || 1),
    weeklyLimit: Number(row.weeklyLimit || 100),
    description: String(row.description || ''),
    priority: Number(row.priority || 0),
    enabled: row.enabled !== false,
  };
  dialogVisible.value = true;
}

async function handleSave() {
  if (!form.value.questionType) return notify.warning('请填写问题类型');
  submitting.value = true;
  try {
    if (editingId.value) {
      const res = await put(`/${factoryId.value}/ai-quota-configs/${editingId.value}`, form.value);
      if (res.success) notify.success('更新成功');
    } else {
      const res = await post(`/${factoryId.value}/ai-quota-configs`, form.value);
      if (res.success) notify.success('创建成功');
    }
    dialogVisible.value = false;
    loadData();
  } catch (e) { console.error(e); }
  finally { submitting.value = false; }
}

async function handleDelete(row: TableRow) {
  try {
    await confirmBox(`确定删除配额规则「${row.questionType}」?`, '删除确认', { type: 'warning' });
    const res = await del(`/${factoryId.value}/ai-quota-configs/${row.id}`);
    if (res.success) { notify.success('删除成功'); loadData(); }
  } catch { /* cancel */ }
}
</script>

<template>
  <div class="page-wrapper">
    <UCard>
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">AI 配额规则</span>
            <span class="data-count">控制各类问题的每周调用配额 / 单次成本</span>
          </div>
          <div class="header-right">
            <CompatButton icon="i-lucide-refresh-cw" @click="loadData">刷新</CompatButton>
            <CompatButton type="primary" icon="i-lucide-plus" @click="openCreate">新建配额规则</CompatButton>
          </div>
        </div>
      </template>

      <CompatTable :loading="loading" :data="tableData" stripe>
        <CompatTableColumn prop="questionType" label="问题类型" width="200" />
        <CompatTableColumn prop="quotaCost" label="单次成本" width="100" align="center" />
        <CompatTableColumn prop="weeklyLimit" label="每周限额" width="120" align="center" />
        <CompatTableColumn prop="description" label="说明" min-width="200" show-overflow-tooltip />
        <CompatTableColumn prop="priority" label="优先级" width="80" align="center" />
        <CompatTableColumn label="状态" width="80">
          <template #default="{ row }">
            <CompatTag v-if="row.enabled" type="success" size="small">启用</CompatTag>
            <CompatTag v-else type="info" size="small">停用</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <CompatButton link type="primary" icon="i-lucide-pencil" @click="openEdit(row)">编辑</CompatButton>
            <CompatButton link type="danger" icon="i-lucide-trash-2" @click="handleDelete(row)">删除</CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <CompatDialog v-model="dialogVisible" :title="dialogTitle" width="500px" destroy-on-close>
      <CompatForm :model="form" label-width="100px">
        <CompatFormItem label="问题类型" required>
          <CompatInput v-model="form.questionType" placeholder="如 SMARTBI_QUERY / FORECAST / DATA_EXPORT" />
        </CompatFormItem>
        <CompatFormItem label="单次成本">
          <CompatInputNumber v-model="form.quotaCost" :min="0" :max="100" style="width: 100%" />
          <span style="font-size: 12px; color: var(--cs-muted); margin-left: 8px">每次调用消耗的配额数</span>
        </CompatFormItem>
        <CompatFormItem label="每周限额">
          <CompatInputNumber v-model="form.weeklyLimit" :min="0" style="width: 100%" />
        </CompatFormItem>
        <CompatFormItem label="优先级">
          <CompatInputNumber v-model="form.priority" :min="0" :max="100" style="width: 100%" />
        </CompatFormItem>
        <CompatFormItem label="启用状态">
          <CompatSwitch v-model="form.enabled" />
        </CompatFormItem>
        <CompatFormItem label="说明">
          <CompatInput v-model="form.description" type="textarea" :rows="3" placeholder="如 SmartBI 自然语言查询 - 每次扣 1, 每周 200" />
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
.page-wrapper { padding: 20px; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.header-left { display: flex; align-items: baseline; gap: 12px; }
.page-title { font-size: 18px; font-weight: 600; }
.data-count { font-size: 13px; color: var(--cs-muted); }
</style>
