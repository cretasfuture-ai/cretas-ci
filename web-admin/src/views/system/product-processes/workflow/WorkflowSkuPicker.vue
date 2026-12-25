<template>
  <div ref="pickerRootRef" class="workflow-sku-picker-shell nodrag nowheel" @wheel.stop>
    <button
      ref="triggerRef"
      type="button"
      role="combobox"
      class="nodrag nowheel workflow-sku-picker"
      :class="[`is-${size || 'small'}`, { 'is-disabled': disabled, 'is-open': dropdownVisible, 'is-empty': !selectedLabel }]"
      :data-testid="testId"
      :disabled="disabled"
      :aria-expanded="dropdownVisible"
      aria-haspopup="listbox"
      @click.stop="toggleDropdown"
      @wheel.stop
      @keydown.esc.stop="closeDropdown"
    >
      <span class="workflow-sku-picker__label" :title="selectedLabel || undefined">
        {{ selectedLabel || placeholder || t('production.workflow_ui.sku_picker_ph') }}
      </span>
      <span class="workflow-sku-picker__caret" aria-hidden="true">▾</span>
    </button>

    <div
      v-if="dropdownVisible && !disabled"
      class="workflow-sku-picker-popper nowheel nodrag"
      role="listbox"
      data-testid="workflow-sku-picker-popper"
      @pointerdown.stop
      @mousedown.stop
      @wheel.stop
      @keydown.esc.stop="closeDropdown"
    >
      <div class="sku-cascader-menu">
        <button
          type="button"
          class="sku-cascader-item"
          :class="{ 'is-active': activeBranch === 'SEMI' }"
          data-testid="sku-branch-semi"
          @click.stop="activeBranch = 'SEMI'"
        >
          <span>{{ t('production.workflow_ui.dlg_semi_finished') }}</span>
          <span aria-hidden="true">›</span>
        </button>
        <button
          type="button"
          class="sku-cascader-item"
          :class="{ 'is-active': activeBranch === 'FINISHED' }"
          data-testid="sku-branch-finished"
          @click.stop="activeBranch = 'FINISHED'"
        >
          <span>{{ t('production.workflow_ui.dlg_finished_good') }}</span>
          <span aria-hidden="true">›</span>
        </button>
      </div>

      <div v-if="activeBranch === 'SEMI'" class="sku-cascader-menu sku-cascader-submenu" data-testid="sku-submenu-semi">
        <div
          class="submenu-search"
          @pointerdown.stop
          @mousedown.stop
          @click.stop
          @keydown.stop
          @wheel.stop
        >
          <CompatInput
            :model-value="semiSearch"
            size="small"
            clearable
            data-testid="sku-search-semi"
            :placeholder="t('production.workflow_ui.sku_search_semi')"
            @update:model-value="setSearchQuery('SEMI', String($event || ''))"
          />
        </div>
        <button
          type="button"
          class="sku-cascader-item create-option"
          data-testid="sku-option-create"
          @click.stop="selectOption(CREATE_SKU_SENTINEL)"
        >
          {{ t('production.workflow_ui.sku_create_semi') }}
        </button>
        <button
          v-for="option in filteredSemiOptions"
          :key="option.id"
          type="button"
          class="sku-cascader-item"
          :class="{ 'is-selected': option.id === modelValue }"
          :data-testid="`sku-option-${option.id}`"
          @click.stop="selectOption(option.id)"
        >
          {{ optionLabel(option) }}
        </button>
        <div v-if="filteredSemiOptions.length === 0" class="sku-cascader-empty">—</div>
      </div>

      <div v-if="activeBranch === 'FINISHED'" class="sku-cascader-menu sku-cascader-submenu" data-testid="sku-submenu-finished">
        <div
          class="submenu-search"
          @pointerdown.stop
          @mousedown.stop
          @click.stop
          @keydown.stop
          @wheel.stop
        >
          <CompatInput
            :model-value="finishedSearch"
            size="small"
            clearable
            data-testid="sku-search-finished"
            :placeholder="t('production.workflow_ui.sku_search_finished')"
            @update:model-value="setSearchQuery('FINISHED', String($event || ''))"
          />
        </div>
        <button
          v-for="option in filteredFinishedOptions"
          :key="option.id"
          type="button"
          class="sku-cascader-item"
          :class="{ 'is-selected': option.id === modelValue }"
          :data-testid="`sku-option-${option.id}`"
          @click.stop="selectOption(option.id)"
        >
          {{ optionLabel(option) }}
        </button>
        <div v-if="filteredFinishedOptions.length === 0" class="sku-cascader-empty">—</div>
      </div>
    </div>
  </div>
</template>

<!--
  ⚠️ 这个常量必须放在**非 setup** 的 script 块里: `<script setup>` 不允许运行时 export
  (`[@vue/compiler-sfc] <script setup> cannot contain ES module exports`)。
  🔴 而 `vue-tsc -b` 对此是**绿的** —— 它只做类型检查, 不跑 SFC 编译。
     判「能不能构建」要看 build/vitest, ⛔ tsc 过了不代表过。
-->
<script lang="ts">
/**
 * 「现场创建半成品 SKU」这条入口的哨兵值。
 *
 * ⛔ 不要在别处再写一遍这个字面量: 消费方按**精确相等**认它, 而消费方永远不会
 * 提到产出方的名字 —— 漂了不会报错, 只会让创建入口变成一个静默存进去的假 id。
 * (2026-09-01 实测: 回料抽屉就是这么坏的。)
 */
export const CREATE_SKU_SENTINEL = '__CREATE__';
</script>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue';
import { CompatInput } from '@/components/compat';
import { useT } from '@/i18n-pilot/useT';
import { matchesSearchText } from './pinyinInitials';

/**
 * 半成品/成品「真·两级」产品选择器，供「物料 Cell」和「工序 Cell 产出行」共用一套组件。
 *
 * 交互（Steve 要求）：下拉一级只显示「半成品 / 成品」两个入口，点「半成品」才展开该分类
 * 下的所有半成品（含现场创建入口），点「成品」展开所有成品 —— 不是把两组平铺在一屏。
 *
 * 面板留在节点 DOM 内（不 teleport）并标记 `nowheel nodrag`，避免 Vue Flow 滚轮缩放
 * 或拖拽抢事件；选中值直接以扁平 skuId（string）emit 给父组件，不产生二级路径假态。
 */

export interface WorkflowSkuPickerOption {
  id: string;
  name: string;
  unit?: string;
  code?: string;
}

interface SkuCascaderNode {
  value: string;
  label: string;
  name?: string;
  code?: string;
  isCreate?: boolean;
  isSearch?: boolean;
  searchKind?: 'SEMI' | 'FINISHED';
  children?: SkuCascaderNode[];
}

const props = defineProps<{
  modelValue: string;
  semiOptions: WorkflowSkuPickerOption[];
  finishedOptions: WorkflowSkuPickerOption[];
  disabled?: boolean;
  size?: 'small' | 'default' | 'large';
  placeholder?: string;
  testId?: string;
}>();

const emit = defineEmits<{
  change: [skuId: string];
}>();

const { t } = useT();
const pickerRootRef = ref<HTMLElement | null>(null);
const triggerRef = ref<HTMLButtonElement | null>(null);
const dropdownVisible = ref(false);
const activeBranch = ref<'SEMI' | 'FINISHED' | null>(null);
const semiSearch = ref('');
const finishedSearch = ref('');

function resolveBranchForValue(value: string): 'SEMI' | 'FINISHED' | null {
  if (!value) return null;
  if (props.semiOptions.some((option) => option.id === value)) return 'SEMI';
  if (props.finishedOptions.some((option) => option.id === value)) return 'FINISHED';
  return null;
}

function togglePopperVisible(visible?: boolean): void {
  const next = typeof visible === 'boolean' ? visible : !dropdownVisible.value;
  if (next && props.disabled) return;
  dropdownVisible.value = next;
  if (next && !activeBranch.value) {
    activeBranch.value = resolveBranchForValue(props.modelValue);
  }
}

function toggleDropdown(): void {
  togglePopperVisible();
}

function closeDropdown(): void {
  togglePopperVisible(false);
}

function focus(): void {
  triggerRef.value?.focus();
}

function handleCloseAllDropdowns(): void {
  closeDropdown();
}

function handleDocumentPointerDown(event: PointerEvent): void {
  if (!dropdownVisible.value) return;
  const target = event.target;
  if (target instanceof Node && pickerRootRef.value?.contains(target)) return;
  closeDropdown();
}

onMounted(() => {
  window.addEventListener('workflow-close-dropdowns', handleCloseAllDropdowns);
  document.addEventListener('pointerdown', handleDocumentPointerDown, true);
});
onUnmounted(() => {
  window.removeEventListener('workflow-close-dropdowns', handleCloseAllDropdowns);
  document.removeEventListener('pointerdown', handleDocumentPointerDown, true);
});

function selectOption(value: string): void {
  if (value.startsWith('__SEARCH_')) return;
  emit('change', value);
  // 选中新项或再次点击当前项后都应立即收起，避免必须改选其它项才能关闭。
  void nextTick(closeDropdown);
}

function optionLabel(option: WorkflowSkuPickerOption): string {
  return `${option.name} · ${option.unit || '-'}`;
}

const selectedLabel = computed(() => {
  if (!props.modelValue) return '';
  const semi = props.semiOptions.find((option) => option.id === props.modelValue);
  if (semi) return `${t('production.workflow_ui.dlg_semi_finished')} / ${optionLabel(semi)}`;
  const finished = props.finishedOptions.find((option) => option.id === props.modelValue);
  if (finished) return `${t('production.workflow_ui.dlg_finished_good')} / ${optionLabel(finished)}`;
  return '';
});

function toNode(option: WorkflowSkuPickerOption): SkuCascaderNode {
  return { value: option.id, label: optionLabel(option), name: option.name, code: option.code };
}

function setSearchQuery(kind: 'SEMI' | 'FINISHED' | undefined, value: string): void {
  if (kind === 'SEMI') semiSearch.value = value;
  if (kind === 'FINISHED') finishedSearch.value = value;
}

function matchesOption(option: WorkflowSkuPickerOption, query: string): boolean {
  const keyword = query.trim();
  if (!keyword) return true;
  return matchesSearchText(keyword, option.name)
    || matchesSearchText(keyword, option.id)
    || matchesSearchText(keyword, option.code || '');
}

const filteredSemiOptions = computed(() => props.semiOptions.filter((option) => matchesOption(option, semiSearch.value)));
const filteredFinishedOptions = computed(() => props.finishedOptions.filter((option) => matchesOption(option, finishedSearch.value)));

// 一级 = 半成品 / 成品；二级 = 各自的 SKU。现场创建入口固定在「半成品」二级首位。
const cascaderOptions = computed<SkuCascaderNode[]>(() => [
  {
    value: '__SEMI__',
    label: t('production.workflow_ui.dlg_semi_finished'),
    children: [
      { value: '__SEARCH_SEMI__', label: t('production.workflow_ui.sku_search_semi_label'), isSearch: true, searchKind: 'SEMI' },
      { value: CREATE_SKU_SENTINEL, label: t('production.workflow_ui.sku_create_semi'), isCreate: true },
      ...filteredSemiOptions.value.map(toNode),
    ],
  },
  {
    value: '__FIN__',
    label: t('production.workflow_ui.dlg_finished_good'),
    children: [
      { value: '__SEARCH_FINISHED__', label: t('production.workflow_ui.sku_search_finished_label'), isSearch: true, searchKind: 'FINISHED' },
      ...filteredFinishedOptions.value.map(toNode),
    ],
  },
]);

/**
 * 搜索过滤：匹配名称/编码/拼音首字母（大小写不限，#2 全局搜索规范）。
 * 现场创建入口在搜索时始终保留（fool-proof Rule 5：找不到匹配也有创建出口，不留死胡同）。
 */
function filterNode(node: { data?: SkuCascaderNode; text?: string }, keyword: string): boolean {
  const data = node.data;
  if (data?.isSearch) return true;
  if (data?.isCreate) return true;
  const kw = (keyword || '').trim();
  if (!kw) return true;
  const name = data?.name || data?.label || '';
  const code = data?.code || '';
  return matchesSearchText(kw, name)
    || matchesSearchText(kw, code)
    || (node.text || '').toLowerCase().includes(kw.toLowerCase());
}

defineExpose({
  togglePopperVisible,
  closeDropdown,
  focus,
  setSearchQuery,
  filterNode,
  cascaderOptions,
});
</script>

<style scoped>
.workflow-sku-picker-shell { position: relative; width: 100%; }
.workflow-sku-picker {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  width: 100%; min-width: 0; padding: 0 8px;
  border: 1px solid var(--cs-border); border-radius: var(--cs-radius-sm, 6px);
  background: var(--cs-surface); color: var(--cs-text);
  font-size: 12px; line-height: 1.4; cursor: pointer; text-align: left;
  transition: border-color var(--cs-duration-fast, 140ms);
}
.workflow-sku-picker.is-small { height: 26px; }
.workflow-sku-picker.is-default { height: 32px; font-size: var(--cs-font, 14px); }
.workflow-sku-picker.is-large { height: 38px; font-size: var(--cs-font, 14px); }
.workflow-sku-picker:hover:not(:disabled),
.workflow-sku-picker.is-open { border-color: var(--cs-primary); }
.workflow-sku-picker:focus-visible { outline: none; box-shadow: var(--cs-focus); border-color: var(--cs-primary); }
.workflow-sku-picker.is-disabled,
.workflow-sku-picker:disabled { background: var(--cs-surface-subtle); color: var(--cs-muted); cursor: not-allowed; }
.workflow-sku-picker.is-empty .workflow-sku-picker__label { color: var(--cs-muted); }
.workflow-sku-picker__label { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.workflow-sku-picker__caret { flex: none; color: var(--cs-muted); font-size: 11px; }

.workflow-sku-picker-popper {
  position: absolute; top: calc(100% + 4px); left: 0; z-index: 40;
  display: flex; min-width: 100%;
  border: 1px solid var(--cs-border); border-radius: var(--cs-radius-sm, 6px);
  background: var(--cs-surface); box-shadow: var(--cs-shadow-overlay);
  overflow: hidden;
}
.sku-cascader-menu {
  display: flex; flex-direction: column; min-width: 112px; max-height: 260px;
  padding: 4px 0; overflow-y: auto;
}
.sku-cascader-submenu { min-width: 240px; border-left: 1px solid var(--cs-border); }
.submenu-search { width: 100%; padding: 4px 10px; box-sizing: border-box; cursor: text; }
.sku-cascader-item {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  width: 100%; padding: 6px 12px; border: 0; background: transparent;
  color: var(--cs-text); font-size: 12px; line-height: 1.4;
  text-align: left; cursor: pointer; white-space: nowrap;
}
.sku-cascader-item:hover,
.sku-cascader-item.is-active { background: var(--cs-surface-subtle); color: var(--cs-primary); }
.sku-cascader-item.is-selected { color: var(--cs-primary); font-weight: 600; }
.sku-cascader-item.create-option { color: var(--cs-primary); font-weight: 600; }
.sku-cascader-empty { padding: 8px 12px; color: var(--cs-muted); font-size: 12px; text-align: center; }
</style>
