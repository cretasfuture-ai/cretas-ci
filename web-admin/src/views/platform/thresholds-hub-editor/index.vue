<!--
  ThresholdsHubEditor — Canvas-Thresholds Phase A 实现 (2026-05-21).

  覆盖范围: 6 类 / ~19 阈值 (per docs/audits/2026-05-21-liushanmen-canvas-process-design.md §P0-1)
    - INVENTORY   库存健康       (11 阈值: turnover/expiry/loss/aging/expiry days)
    - IOT         冷链/环境      (5 阈值: cold-chain/normal temp/humidity)
    - CREDIT      客户信用       (1 阈值: warning_ratio)
    - BOM         BOM 递归       (1 阈值: max_depth)
    - SHORTAGE    缺料分析       (1 阈值: production_lead_days)
    - AI          AI 复杂度路由  (3 阈值: fast/analysis/multi_agent)

  Backend: /api/mobile/{factoryId}/canvas-thresholds
  防呆 (Rule 1+2+5): 显示当前值/默认值/单位/描述 — 编辑 dialog 携带 min/max 校验, 防止存非法值.
-->
<template>
  <div class="thresholds-hub-editor">
    <div class="panel-header">
      <h3>阈值参数中心</h3>
      <div class="panel-actions">
        <CompatTag size="small" type="info">factoryId: {{ factoryId }}</CompatTag>
        <CompatButton type="warning" size="small" @click="onResetCurrentCategory" :disabled="loading">
          重置当前类别为默认
        </CompatButton>
        <CompatButton size="small" @click="loadCurrent" :disabled="loading">刷新</CompatButton>
      </div>
    </div>

    <CompatTabs v-model="activeCategory" class="category-tabs" @tab-change="loadCurrent">
      <CompatTabPane
        v-for="cat in CATEGORY_ORDER"
        :key="cat"
        :label="ThresholdCategoryLabels[cat]"
        :name="cat"
      >
        <CompatTable
          :loading="loading"
          :data="rows"
          stripe
          style="width: 100%"
          empty-text="此类别尚无阈值配置 (按需新增, 或全局默认 '*' 中已有)"
        >
          <CompatTableColumn prop="thresholdKey" label="键 (key)" min-width="220">
            <template #default="{ row }">
              <code class="key-cell">{{ row.thresholdKey }}</code>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="当前值" min-width="120">
            <template #default="{ row }">
              <span :class="{ 'value-overridden': row.thresholdValue !== row.defaultValue }">
                {{ row.thresholdValue }}
              </span>
              <span class="unit-text" v-if="row.unit"> {{ row.unit }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="defaultValue" label="默认值" min-width="100">
            <template #default="{ row }">
              <span class="default-text">{{ row.defaultValue }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="valueType" label="类型" width="100">
            <template #default="{ row }">
              <CompatTag size="small" :type="valueTypeTagType(row.valueType)">
                {{ row.valueType }}
              </CompatTag>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="description" label="描述" min-width="180" />
          <CompatTableColumn label="状态" width="80">
            <template #default="{ row }">
              <CompatTag size="small" :type="row.enabled ? 'success' : 'info'">
                {{ row.enabled ? '启用' : '禁用' }}
              </CompatTag>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <CompatButton size="small" type="primary" link @click="openEditDialog(row)">
                编辑
              </CompatButton>
              <CompatButton
                size="small"
                type="warning"
                link
                @click="onResetRow(row)"
                :disabled="row.thresholdValue === row.defaultValue"
              >
                重置
              </CompatButton>
              <CompatButton size="small" type="danger" link @click="onDeleteRow(row)">
                删除
              </CompatButton>
            </template>
          </CompatTableColumn>
        </CompatTable>
      </CompatTabPane>
    </CompatTabs>

    <!-- Edit Dialog -->
    <CompatDialog
      v-model="editDialogVisible"
      :title="`编辑阈值: ${editingRow?.thresholdKey ?? ''}`"
      width="540px"
      :close-on-click-modal="false"
    >
      <CompatForm
        v-if="editingRow"
        ref="editFormRef"
        :model="editForm"
        :rules="editRules"
        label-width="110px"
      >
        <CompatFormItem label="thresholdKey">
          <CompatInput :model-value="editingRow.thresholdKey" disabled />
        </CompatFormItem>
        <CompatFormItem label="分类">
          <CompatTag>{{ ThresholdCategoryLabels[editingRow.category] }}</CompatTag>
        </CompatFormItem>
        <CompatFormItem label="类型">
          <CompatTag :type="valueTypeTagType(editingRow.valueType)">
            {{ editingRow.valueType }}
          </CompatTag>
        </CompatFormItem>
        <CompatFormItem label="当前值" prop="thresholdValue">
          <CompatInput
            v-model="editForm.thresholdValue"
            :placeholder="`默认 ${editingRow.defaultValue}${editingRow.unit ? ' ' + editingRow.unit : ''}`"
          >
            <template v-if="editingRow.unit" #append>
              <span class="input-append">{{ editingRow.unit }}</span>
            </template>
          </CompatInput>
          <div class="form-hint" v-if="editingRow.minValue || editingRow.maxValue">
            合法范围:
            <span v-if="editingRow.minValue">≥ {{ editingRow.minValue }}</span>
            <span v-if="editingRow.minValue && editingRow.maxValue">, </span>
            <span v-if="editingRow.maxValue">≤ {{ editingRow.maxValue }}</span>
          </div>
          <div class="form-hint" v-else>无范围限制</div>
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="editForm.description" type="textarea" :rows="2" />
        </CompatFormItem>
        <CompatFormItem label="启用">
          <CompatSwitch v-model="editForm.enabled" />
          <span class="form-hint" style="margin-left: 12px;">
            禁用时此阈值不生效, service 回退到全局默认或 hard-coded fallback.
          </span>
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="editDialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="saving" @click="onSaveEdit">保存</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, watch } from 'vue';
import {
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatSwitch,
  CompatTabPane,
  CompatTable,
  CompatTableColumn,
  CompatTabs,
  CompatTag,
  type CompatFormInstance,
  type CompatFormRules,
} from '@/components/compat';
import { usePlatformBFeedback } from '@/views/platform/platformBFeedback';
import {
  listThresholds,
  updateThreshold,
  deleteThreshold,
  resetCategoryToDefault,
  ThresholdCategoryLabels,
  type FactoryThreshold,
  type ThresholdCategory,
  type ThresholdValueType,
  type UpdateThresholdRequest,
} from '@/api/thresholdsHub';

const props = defineProps<{
  factoryId: string;
}>();

const { notify, confirmBox } = usePlatformBFeedback();

const CATEGORY_ORDER: ThresholdCategory[] = [
  'INVENTORY', 'IOT', 'CREDIT', 'BOM', 'SHORTAGE', 'AI',
  'SALES', 'PURCHASE', 'PRICING', 'PRODUCTION', 'PROCUREMENT',
  'QUALITY', 'FINANCE', 'PROCESSING', 'EFFICIENCY',
];
const activeCategory = ref<ThresholdCategory>('INVENTORY');
const rows = ref<FactoryThreshold[]>([]);
const loading = ref(false);
const saving = ref(false);

// Edit dialog state
const editDialogVisible = ref(false);
const editingRow = ref<FactoryThreshold | null>(null);
const editForm = reactive<{ thresholdValue: string; description: string; enabled: boolean }>({
  thresholdValue: '',
  description: '',
  enabled: true,
});
const editFormRef = ref<CompatFormInstance | null>(null);

const editRules: CompatFormRules = {
  thresholdValue: [
    { required: true, message: '请输入阈值', trigger: 'blur' },
    { validator: validateValueByType, trigger: 'blur' },
    { validator: validateRange, trigger: 'blur' },
  ],
};

function validateValueByType(_rule: unknown, value: unknown, callback: (err?: Error) => void) {
  const str = String(value ?? '');
  if (!str || !editingRow.value) return callback();
  const type = editingRow.value.valueType;
  if (type === 'INTEGER') {
    if (!/^-?\d+$/.test(str)) return callback(new Error('必须是整数'));
  } else if (type === 'DECIMAL' || type === 'DOUBLE') {
    if (!/^-?\d+(\.\d+)?$/.test(str)) return callback(new Error(`必须是 ${type === 'DECIMAL' ? '十进制数' : '浮点数'}`));
  }
  callback();
}

function validateRange(_rule: unknown, value: unknown, callback: (err?: Error) => void) {
  const str = String(value ?? '');
  if (!str || !editingRow.value) return callback();
  const row = editingRow.value;
  if (row.valueType === 'STRING') return callback();
  const num = Number(str);
  if (isNaN(num)) return callback(); // already caught by validateValueByType
  if (row.minValue && num < Number(row.minValue)) {
    return callback(new Error(`不能小于 ${row.minValue}`));
  }
  if (row.maxValue && num > Number(row.maxValue)) {
    return callback(new Error(`不能大于 ${row.maxValue}`));
  }
  callback();
}

function valueTypeTagType(t: ThresholdValueType): 'success' | 'warning' | 'info' | 'primary' {
  switch (t) {
    case 'INTEGER': return 'primary';
    case 'DECIMAL': return 'success';
    case 'DOUBLE': return 'warning';
    default: return 'info';
  }
}

async function loadCurrent() {
  if (!props.factoryId) return;
  loading.value = true;
  try {
    rows.value = await listThresholds(props.factoryId, activeCategory.value);
  } catch (e) {
    console.error('[ThresholdsHub] load failed:', e);
  } finally {
    loading.value = false;
  }
}

function openEditDialog(row: FactoryThreshold) {
  editingRow.value = row;
  editForm.thresholdValue = row.thresholdValue;
  editForm.description = row.description ?? '';
  editForm.enabled = row.enabled;
  editDialogVisible.value = true;
}

async function onSaveEdit() {
  if (!editingRow.value || !editFormRef.value) return;
  const valid = await editFormRef.value.validate().catch(() => false);
  if (!valid) return;
  saving.value = true;
  try {
    const payload: UpdateThresholdRequest = {
      thresholdValue: editForm.thresholdValue,
      description: editForm.description,
      enabled: editForm.enabled,
      version: editingRow.value.version,
    };
    await updateThreshold(props.factoryId, editingRow.value.id, payload);
    notify.success('阈值已更新');
    editDialogVisible.value = false;
    await loadCurrent();
  } catch (e) {
    // request interceptor 会展示 sticky error toast; here just log.
    console.error('[ThresholdsHub] update failed:', e);
  } finally {
    saving.value = false;
  }
}

async function onResetRow(row: FactoryThreshold) {
  try {
    await confirmBox(
      `将 "${row.thresholdKey}" 重置为默认值 ${row.defaultValue}${row.unit ?? ''}?`,
      '确认重置',
      { type: 'warning', confirmButtonText: '重置', cancelButtonText: '取消' },
    );
  } catch {
    return;
  }
  try {
    await updateThreshold(props.factoryId, row.id, {
      thresholdValue: row.defaultValue,
      version: row.version,
    });
    notify.success('已重置到默认值');
    await loadCurrent();
  } catch (e) {
    console.error('[ThresholdsHub] reset row failed:', e);
  }
}

async function onResetCurrentCategory() {
  const label = ThresholdCategoryLabels[activeCategory.value];
  try {
    await confirmBox(
      `将 [${label}] 类别下所有阈值重置为默认值? 此操作不可撤销.`,
      '批量重置确认',
      { type: 'warning', confirmButtonText: '批量重置', cancelButtonText: '取消' },
    );
  } catch {
    return;
  }
  try {
    const updated = await resetCategoryToDefault(props.factoryId, activeCategory.value);
    notify.success(`已重置 ${updated} 个阈值`);
    await loadCurrent();
  } catch (e) {
    console.error('[ThresholdsHub] batch reset failed:', e);
  }
}

async function onDeleteRow(row: FactoryThreshold) {
  try {
    await confirmBox(
      `删除阈值 "${row.thresholdKey}"? 删除后 service 将回退到全局默认或 hard-coded fallback.`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    );
  } catch {
    return;
  }
  try {
    await deleteThreshold(props.factoryId, row.id);
    notify.success('阈值已删除');
    await loadCurrent();
  } catch (e) {
    console.error('[ThresholdsHub] delete failed:', e);
  }
}

watch(() => props.factoryId, () => {
  if (props.factoryId) loadCurrent();
});

onMounted(() => {
  if (props.factoryId) loadCurrent();
});
</script>

<style scoped>
.thresholds-hub-editor {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: 12px;
  gap: 12px;
}
.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.panel-header h3 {
  margin: 0;
  font-size: 16px;
  color: var(--cs-text);
}
.panel-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
.category-tabs {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.category-tabs :deep([role="tabpanel"]) {
  flex: 1;
  overflow: auto;
}
.key-cell {
  font-family: ui-monospace, monospace;
  font-size: 12px;
  background: var(--cs-surface-subtle);
  padding: 2px 6px;
  border-radius: 3px;
}
.value-overridden {
  font-weight: 600;
  color: var(--cs-warning);
}
.default-text {
  color: var(--cs-muted);
}
.unit-text {
  color: var(--cs-muted);
  font-size: 12px;
  margin-left: 4px;
}
.input-append {
  display: inline-flex;
  align-items: center;
  padding: 0 10px;
  border: 1px solid var(--cs-border);
  border-left: 0;
  border-radius: 0 var(--cs-radius-sm) var(--cs-radius-sm) 0;
  background: var(--cs-surface-subtle);
  color: var(--cs-muted);
  font-size: 12px;
  white-space: nowrap;
}
.form-hint {
  font-size: 12px;
  color: var(--cs-muted);
  margin-top: 4px;
}
</style>
