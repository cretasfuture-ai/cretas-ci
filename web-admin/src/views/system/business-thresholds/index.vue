<!--
  业务阈值配置 (System Business Thresholds) — 2026-08-28.

  Owner 要求原话:「得有一个模块专门去设置这个东西」。

  背景: 阈值参数中心后端 (CanvasThresholdsController) 与前端 API/编辑器组件
  (thresholdsHub.ts / thresholds-hub-editor/index.vue) 早就存在，但编辑器组件此前
  只内嵌在 canvas-editor 页面里，没有独立路由 / 菜单入口 —— 工厂管理员点不到。
  本页把同一套能力做成一个真正能从菜单点进来的工厂侧独立页面。

  Backend: GET/POST/PUT/DELETE /api/mobile/{factoryId}/canvas-thresholds
           POST .../canvas-thresholds/reset-to-default?category=

  🔴 不做百分比换算 — 阈值中心的值按 valueType 原样存字符串, unit 只是显示后缀,
     不是 factory_settings 那套"存小数/显示百分比"的约定。照原值显示和提交。

  RBAC: 读写均需 system:read_write — 非管理员时保存/重置按钮禁用 (canWrite('system'))。
  防呆设计: 批量重置带 confirmBox 二次确认 (分类名 + 后果说明)，
            照 finance/gross-margin-redline/index.vue 的既有 pattern。
-->
<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { thresholdDisplayName } from './thresholdLabel';
import QualityHoldScopeSettings from './QualityHoldScopeSettings.vue';
import QuarantineSettings from './QuarantineSettings.vue';
import { DEDICATED_CARD_KEYS } from './dedicatedKeys';
import { useT } from '@/i18n-pilot/useT';
import { usePermissionStore } from '@/store/modules/permission';
import {
  CompatButton,
  CompatInput,
  CompatInputNumber,
  CompatSwitch,
  CompatTabPane,
  CompatTable,
  CompatTableColumn,
  CompatTabs,
  CompatTag,
  CompatTooltip,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import {
  listThresholds,
  createThreshold,
  updateThreshold,
  resetCategoryToDefault,
  ThresholdCategoryLabels,
  type FactoryThreshold,
  type ThresholdCategory,
  type ThresholdValueType,
} from '@/api/thresholdsHub';

const authStore = useAuthStore();
const { t } = useT();
const { notify, confirmBox } = useSystemFeedback();
const permissionStore = usePermissionStore();
const factoryId = computed(() => authStore.factoryId);

/** 仅 system:read_write (工厂超管等) 可写。控制保存/重置按钮显隐/禁用。 */
const canWrite = computed(() => permissionStore.canWrite('system'));

/** 15 大类 — 与后端 ThresholdCategory 枚举同步 (2026-08-28 由 6 扩到 15)。 */
const CATEGORY_ORDER: ThresholdCategory[] = [
  'INVENTORY', 'IOT', 'CREDIT', 'BOM', 'SHORTAGE', 'AI',
  'SALES', 'PURCHASE', 'PRICING', 'PRODUCTION', 'PROCUREMENT',
  'QUALITY', 'FINANCE', 'PROCESSING', 'EFFICIENCY',
];

/** 表格行的可编辑草稿字段 — 与原始数据分开，避免用户输入中途覆盖服务端字段。 */
interface EditableRow extends FactoryThreshold {
  _editValue: string;
  _editEnabled: boolean;
}

function thresholdName(row: FactoryThreshold): string {
  return isStatementAmountThreshold(row) ? t('common.statementAmount.label') : thresholdDisplayName(row);
}

function isStatementAmountThreshold(row: FactoryThreshold): boolean {
  return row.thresholdKey === 'finance.permission.statement_amount_view';
}

const activeCategory = ref<ThresholdCategory>('INVENTORY');
const rows = ref<EditableRow[]>([]);
const loading = ref(false);
const savingId = ref<string | null>(null);
const resetting = ref(false);

/** 字符串 -> number|undefined, 供 CompatInputNumber 使用 (空串/非数字一律 undefined). */
function numOrUndef(v: string): number | undefined {
  if (v === '' || v === null || v === undefined) return undefined;
  const n = Number(v);
  return Number.isNaN(n) ? undefined : n;
}

function boundOrUndef(v: string | null | undefined): number | undefined {
  if (v === null || v === undefined || v === '') return undefined;
  const n = Number(v);
  return Number.isNaN(n) ? undefined : n;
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
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const data = await listThresholds(factoryId.value, activeCategory.value);
    // 有专门卡片的开关不在通用表里出现: 写入口只留卡片那一处 (QC-HOLD-SCOPE-CONFIG-1201)
    rows.value = data.filter((r) => !DEDICATED_CARD_KEYS.has(r.thresholdKey)).map((r) => ({
      ...r,
      _editValue: r.thresholdValue,
      _editEnabled: r.enabled,
    }));
  } catch (e) {
    // request 拦截器已经弹过 sticky error toast (见 request.ts response interceptor);
    // 这里只记录，不重复弹一遍。
    console.error('[BusinessThresholds] load failed:', e);
  } finally {
    loading.value = false;
  }
}

async function onSaveRow(row: EditableRow) {
  if (!factoryId.value || !canWrite.value) return;
  savingId.value = row.id;
  try {
    if (row.inherited) {
      // 🔴 这一行是从全局 '*' 继承来的, 它的 id 属于【全局那一行】。
      //    对它 PUT 会改掉全局默认值 —— 影响所有工厂, 不只本厂。
      //    ⇒ 必须 POST 建一条本厂 override。后端 create 端点带唯一性防呆(409)。
      await createThreshold(factoryId.value, {
        thresholdKey: row.thresholdKey,
        category: row.category,
        valueType: row.valueType,
        thresholdValue: row._editValue,
        defaultValue: row.defaultValue,
        description: row.description,
        unit: row.unit,
        minValue: row.minValue,
        maxValue: row.maxValue,
        enabled: row._editEnabled,
      });
      notify.success(`「${thresholdName(row)}」已保存为本厂配置`);
    } else {
      await updateThreshold(factoryId.value, row.id, {
        thresholdValue: row._editValue,
        enabled: row._editEnabled,
        version: row.version,
      });
      notify.success(`「${thresholdName(row)}」已保存`);
    }
    await loadCurrent();
  } catch (e) {
    console.error('[BusinessThresholds] save row failed:', e);
  } finally {
    savingId.value = null;
  }
}

async function onResetCategory() {
  if (!factoryId.value || !canWrite.value) return;
  const label = ThresholdCategoryLabels[activeCategory.value] ?? activeCategory.value;
  try {
    await confirmBox(
      `确认将「${label}」分类下所有阈值恢复为默认值？此操作会覆盖已自定义的配置，且不可撤销。`,
      '恢复默认值确认',
      { type: 'warning', confirmButtonText: '确认恢复', cancelButtonText: '取消' },
    );
  } catch {
    return;
  }
  resetting.value = true;
  try {
    const updated = await resetCategoryToDefault(factoryId.value, activeCategory.value);
    notify.success(`已恢复 ${updated} 项阈值为默认值`);
    await loadCurrent();
  } catch (e) {
    console.error('[BusinessThresholds] reset category failed:', e);
  } finally {
    resetting.value = false;
  }
}

function onTabChange() {
  // 🔴 切分类瞬间必须先清空 rows —— 否则新面板会先渲染上一个分类的旧数据
  // (loadCurrent 是异步的, 在它 resolve 之前, 共享的 rows ref 仍是切换前的内容)。
  rows.value = [];
  loadCurrent();
}

onMounted(() => {
  loadCurrent();
});
</script>

<template>
  <div class="page-wrapper">
    <UCard class="page-card" :ui="{ header: 'px-5 py-4 border-b border-default', body: 'flex-1 flex flex-col px-5 py-4' }">
      <template #header>
        <div class="card-header">
          <span class="page-title">业务阈值配置</span>
          <span class="page-subtitle">工厂各业务模块的可配置阈值参数中心 — 按分类查看/编辑/恢复默认</span>
        </div>
      </template>

      <!--
        🔴 2026-08-29 修复: 表格只渲染一份, 放在 CompatTabs 外面, 由 activeCategory 驱动。
        之前表格写在 v-for 循环内部, 15 个分类各自的 CompatTabPane 里都塞一份
        表格组件——但绑的是同一个共享 rows ref, 于是 DOM 里同时存在
        15 份完全相同的行 (页签组件默认把已访问过的面板用 v-show 隐藏,
        不会卸载, 所以数量只增不减)。表格移出循环后, 整个页面任意时刻只有一份
        CompatTable, 天然不可能重复。
        写法参照本仓既有约定 (web-admin/src/views/sales/orders/list.vue 的
        页签 + 生命周期过滤器): CompatTabPane 只承载 label, 不承载内容。
      -->
      <div class="thresholds-body">
        <CompatTabs v-model="activeCategory" class="threshold-tabs" @tab-change="onTabChange">
          <CompatTabPane
            v-for="cat in CATEGORY_ORDER"
            :key="cat"
            :label="ThresholdCategoryLabels[cat] ?? cat"
            :name="cat"
          />
        </CompatTabs>

        <div class="tab-actions">
          <CompatButton
            type="warning"
            size="small"
            :loading="resetting"
            :disabled="!canWrite || loading"
            @click="onResetCategory"
          >
            恢复默认值
          </CompatButton>
          <CompatButton size="small" :disabled="loading" @click="loadCurrent">刷新</CompatButton>
        </div>

        <QualityHoldScopeSettings
          v-if="activeCategory === 'QUALITY'"
          :factory-id="factoryId"
          :can-write="canWrite"
        />
        <QuarantineSettings
          v-if="activeCategory === 'QUALITY'"
          :factory-id="factoryId"
          :can-write="canWrite"
        />

        <CompatTable
          :loading="loading"
          :data="rows"
          stripe
          style="width: 100%"
          empty-text="此分类下暂无阈值配置"
        >
          <CompatTableColumn prop="thresholdKey" label="配置项" min-width="230">
            <template #default="{ row }">
              <CompatTooltip :content="`配置键：${row.thresholdKey}`" placement="top">
                <span class="key-cell" :data-key="row.thresholdKey">{{ thresholdName(row) }}</span>
              </CompatTooltip>
              <!-- 继承行必须一眼看得出来: 它现在用的是全局默认值, 本厂还没有自己的配置。
                   不标出来的话, 用户分不清"这是本厂设的"还是"这是所有厂共用的"。 -->
              <CompatTag v-if="row.inherited" size="small" type="info" effect="plain" class="inherit-tag">
                继承全局
              </CompatTag>
            </template>
          </CompatTableColumn>
          <CompatTableColumn prop="description" label="描述" min-width="220">
            <template #default="{ row }">
              {{ isStatementAmountThreshold(row) ? t('common.statementAmount.thresholdHelp') : row.description }}
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="类型" width="90">
            <template #default="{ row }">
              <CompatTag size="small" :type="valueTypeTagType(row.valueType)">{{ row.valueType }}</CompatTag>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="当前值" min-width="200">
            <template #default="{ row }: { row: EditableRow }">
              <CompatInputNumber
                v-if="row.valueType !== 'STRING'"
                :model-value="numOrUndef(row._editValue)"
                :min="boundOrUndef(row.minValue)"
                :max="boundOrUndef(row.maxValue)"
                :precision="row.valueType === 'INTEGER' ? 0 : undefined"
                :step="row.valueType === 'INTEGER' ? 1 : 0.1"
                :disabled="!canWrite"
                size="small"
                controls-position="right"
                style="width: 140px"
                @update:model-value="(v: number | undefined) => (row._editValue = v === undefined || v === null ? '' : String(v))"
              />
              <CompatInput
                v-else
                v-model="row._editValue"
                :disabled="!canWrite"
                size="small"
                style="width: 160px"
              />
              <span v-if="row.unit" class="unit-text"> {{ row.unit }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="默认值" min-width="110">
            <template #default="{ row }">
              <span class="default-text">{{ row.defaultValue }}{{ row.unit ? ' ' + row.unit : '' }}</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="范围" min-width="140">
            <template #default="{ row }">
              <span v-if="row.minValue || row.maxValue" class="range-text">
                <span v-if="row.minValue">≥ {{ row.minValue }}</span>
                <span v-if="row.minValue && row.maxValue">, </span>
                <span v-if="row.maxValue">≤ {{ row.maxValue }}</span>
              </span>
              <span v-else class="range-text">无限制</span>
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="启用" width="80">
            <template #default="{ row }: { row: EditableRow }">
              <CompatSwitch v-model="row._editEnabled" :disabled="!canWrite" />
            </template>
          </CompatTableColumn>
          <CompatTableColumn label="操作" width="100" fixed="right">
            <template #default="{ row }: { row: EditableRow }">
              <CompatButton
                size="small"
                type="primary"
                link
                :loading="savingId === row.id"
                :disabled="!canWrite"
                @click="onSaveRow(row)"
              >
                保存
              </CompatButton>
            </template>
          </CompatTableColumn>
        </CompatTable>
      </div>
    </UCard>
  </div>
</template>

<style lang="scss" scoped>
.page-wrapper {
  height: 100%;
  width: 100%;
  display: flex;
  flex-direction: column;
}

.page-card {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.card-header {
  display: flex;
  flex-direction: column;
  gap: 4px;

  .page-title {
    font-size: 16px;
    font-weight: 600;
    color: var(--cs-text);
  }

  .page-subtitle {
    font-size: 12px;
    color: var(--cs-muted);
  }
}

.thresholds-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.tab-actions {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.key-cell {
  font-size: 13px;
  background: var(--cs-surface-subtle);
  padding: 2px 6px;
  border-radius: 3px;
}

.default-text,
.range-text {
  color: var(--cs-muted);
  font-size: 12px;
}

.unit-text {
  color: var(--cs-muted);
  font-size: 12px;
  margin-left: 4px;
}
</style>
