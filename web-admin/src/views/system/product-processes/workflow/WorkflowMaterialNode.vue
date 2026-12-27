<template>
  <div
    ref="materialNodeRef"
    class="material-node"
    :class="[`kind-${kind.toLowerCase()}`, {
      selected,
      'wf-dim': isConnectDimmed,
      'wf-valid': isValidConnectTarget,
      'unit-error': !!unitError,
      'validation-error': !!validationError,
      'validation-attention': validationAttention,
      byproduct: data?.isByproduct === true,
      defective: data?.isDefective === true,
      'external-source': data?.inputSource === 'EXTERNAL',
    }]"
    :data-testid="data?.isByproduct === true
      ? 'byproduct-cell'
      : data?.isDefective === true ? 'defective-cell' : undefined"
  >
    <Handle v-if="kind !== 'RAW_MATERIAL'" type="target" :position="Position.Left" id="input" />
    <Handle v-if="kind !== 'FINISHED_GOOD'" type="source" :position="Position.Right" id="output" />
    <!-- FINISHED_GOOD 没有真实的下游产出 handle(它是终端), 但 BOM 浮层的包材 cell
         需要从它引一条投影连线出去 —— 用独立 id 的 handle 承载, 不与上面的 "output"
         (真实工艺连线用)混用, 两者互斥(kind 不可能同时满足两个 v-if)。
         ⛔ :connectable="false" 是硬约束, 不是可省的默认值: 这个 handle 只是给浮层投影连线
         挂点用的视觉锚点, 绝不能被用来发起/接受真实拖拽连线 —— evaluateWorkflowConnection
         把 "非 PROCESS → PROCESS" 一律判合法, 如果这个 handle 可连, 用户从"成品"拖一条线
         到任意工序就会被 onConnect/attachInputBinding 当真写进该工序 data.ports 里一个
         真实 INPUT 端口, 而 stripBomOverlay 序列化闸对此完全无能为力 —— 腐败发生在一个
         真实节点内部, 不是挂了浮层前缀的节点。见 final-fix-report.md must-fix #2。 -->
    <Handle
      v-if="kind === 'FINISHED_GOOD'"
      type="target"
      :position="Position.Top"
      :id="PACK_OVERLAY_TARGET_HANDLE"
      :connectable="false"
    />

    <button
      v-if="canWrite"
      type="button"
      class="cell-delete nodrag"
      :title="t('production.workflow_ui.delete_cell')"
      data-testid="delete-material-cell"
      @click.stop="emit('delete')"
    >{{ t('production.workflow_ui.delete_btn') }}</button>

    <div class="node-heading">
      <span class="kind-mark">{{ kindMark }}</span>
      <div class="kind-label">{{ kindLabel }}</div>
      <div class="heading-actions">
        <CompatTag size="small" :type="data.skuId ? 'success' : 'warning'">
          {{ data.skuId ? t('production.workflow_ui.bound') : t('production.workflow_ui.unbound') }}
        </CompatTag>
        <CompatTag
          v-if="data.inputSource === 'EXTERNAL'"
          size="small"
          type="info"
          data-testid="external-source-badge"
        >{{ t('production.workflow_ui.external_source') }}</CompatTag>
        <button
          v-if="canWrite && data.skuId && (kind === 'SEMI_FINISHED' || kind === 'FINISHED_GOOD')"
          type="button"
          class="quick-edit nodrag"
          :title="t('production.workflow_ui.quick_edit_sku_title')"
          :aria-label="t('production.workflow_ui.quick_edit_sku_aria')"
          @click.stop="emit('editSku')"
        >✎</button>
      </div>
      <div class="material-name" :title="workflowMaterialName(data)">
        {{ workflowMaterialName(data) }}
      </div>
    </div>

    <div class="identity-row">
      <span>SKU</span>
      <strong>{{ skuLabel }}</strong>
    </div>
    <div v-if="data.specification" class="specification">{{ data.specification }}</div>
    <div v-if="unitError" class="unit-error-message" data-testid="unit-error">
      {{ unitError }}
    </div>
    <div v-if="validationError" class="validation-error-message" data-testid="binding-validation-error">
      <strong>{{ t('production.workflow_ui.bind_sku_here') }}</strong>
      <span>{{ validationError }}</span>
    </div>

    <div
      v-if="showRawBindingPicker && rawMaterialSegments.length > 0"
      class="raw-category-filter-shell nodrag nowheel"
      data-testid="raw-segment-filter-shell"
      @wheel.stop
    >
      <div class="raw-category-control">
        <button
          type="button"
          class="raw-category-filter nodrag nowheel"
          :class="{ 'is-empty': !selectedRawSegmentLabel, 'is-open': rawSegmentDropdownVisible }"
          data-testid="raw-segment-filter"
          :aria-expanded="rawSegmentDropdownVisible"
          aria-haspopup="listbox"
          @click.stop="toggleRawSegmentDropdown()"
          @keydown.esc.stop="closeRawSegmentDropdown"
        >
          <span class="raw-category-filter__label" :title="selectedRawSegmentLabel || undefined">
            {{ selectedRawSegmentLabel || t('production.workflow_ui.filter_segment_ph') }}
          </span>
          <span class="raw-category-filter__caret" aria-hidden="true">▾</span>
        </button>
        <button
          v-if="selectedRawSegmentPath.length > 0"
          type="button"
          class="raw-category-clear nodrag"
          data-testid="raw-segment-filter-clear"
          :aria-label="t('common.action.clear')"
          @click.stop="clearRawSegmentPath"
        >×</button>
      </div>
      <div
        v-if="rawSegmentDropdownVisible"
        class="workflow-raw-segment-popper nowheel nodrag"
        role="listbox"
        data-testid="raw-segment-popper"
        @pointerdown.stop
        @mousedown.stop
        @wheel.stop
        @keydown.esc.stop="closeRawSegmentDropdown"
      >
        <div class="raw-segment-search" @click.stop @keydown.stop>
          <CompatInput
            v-model="rawSegmentSearch"
            size="small"
            clearable
            data-testid="raw-segment-search"
            :placeholder="t('production.workflow_ui.filter_segment_ph')"
          />
        </div>
        <div v-if="rawSegmentSearch.trim()" class="raw-segment-search-list">
          <button
            v-for="entry in filteredSegmentEntries"
            :key="entry.path.join('/')"
            type="button"
            class="raw-segment-item"
            :class="{ 'is-selected': entry.path.join('/') === selectedRawSegmentPath.join('/') }"
            :data-testid="`raw-segment-option-${entry.code}`"
            @click.stop="selectRawSegment(entry.path, false)"
          >{{ entry.fullLabel }}</button>
          <div v-if="filteredSegmentEntries.length === 0" class="raw-segment-empty">—</div>
        </div>
        <div v-else class="raw-segment-columns">
          <div
            v-for="(column, levelIndex) in segmentColumns"
            :key="levelIndex"
            class="raw-segment-col"
          >
            <button
              v-for="node in column"
              :key="node.segmentCode"
              type="button"
              class="raw-segment-item"
              :class="{
                'is-selected': selectedRawSegmentPath[levelIndex] === node.segmentCode,
                'is-active': activeRawSegmentPath[levelIndex] === node.segmentCode,
              }"
              :data-testid="`raw-segment-option-${node.segmentCode}`"
              @click.stop="selectRawSegmentAtLevel(levelIndex, node)"
            >
              <span>{{ node.segmentLabel }}</span>
              <span v-if="node.children?.length" aria-hidden="true">›</span>
            </button>
          </div>
        </div>
      </div>
    </div>

    <CompatSelect
      v-if="showRawBindingPicker"
      ref="rawSelectorRef"
      class="nodrag nowheel raw-selector"
      :model-value="data.skuId"
      :placeholder="t('production.workflow_ui.select_raw_ph')"
      filterable
      size="small"
      :teleported="false"
      popper-class="workflow-raw-selector-popper nowheel nodrag"
      :filter-method="handleRawFilter"
      @visible-change="handleRawVisibleChange"
      @change="(value) => handleSelectRawSku(String(value ?? ''))"
    >
      <CompatOptionGroup v-if="bomRawOptions.length > 0" :label="t('production.workflow_ui.bom_raw_group')" data-testid="bom-raw-group">
        <CompatOption
          v-for="option in filteredBomRawOptions"
          :key="option.id"
          :label="`${option.code ? `${option.code} — ` : ''}${option.name} · ${option.unit || '-'}`"
          :value="option.id"
        />
      </CompatOptionGroup>
      <CompatOptionGroup :label="otherRawGroupLabel" data-testid="other-raw-group">
        <CompatOption
          v-for="option in filteredOtherRawOptions"
          :key="option.id"
          :label="`${option.code ? `${option.code} — ` : ''}${option.name} · ${option.unit || '-'}`"
          :value="option.id"
        />
      </CompatOptionGroup>
    </CompatSelect>
    <WorkflowSkuPicker
      v-if="(kind === 'SEMI_FINISHED' || kind === 'FINISHED_GOOD') && !isByproduct && canWrite"
      class="sku-selector"
      test-id="material-sku-select"
      :model-value="data.skuId"
      :semi-options="semiOptions"
      :finished-options="finishedOptions"
      @change="(value) => emit('selectSku', value)"
    />

    <!--
      不良品说明 —— 它**没有额外配置项**(名称/SKU/单位上面已经能填完), 这里只说清它是什么。
      ⛔ 措辞不许出现「判废」「不入库」: 它照常报工、照常入库存着。这条不是客气话 ——
         `workflowOutputOptions` 只把副产滤掉, 没有标记的半成品产出走的就是这条默认路径。
      ⛔ 也不许写成「复查通过会自动变回料」: 没有那个流转, 回投是人在回料 Cell 那边报的。
    -->
    <p v-if="isDefective" class="defective-note" data-testid="defective-note">
      {{ t('production.workflow_ui.defective_note') }}
    </p>

    <!--
      回料配置入口 —— 显示名称/SKU/计量单位在上面已经可编辑, 这里补的是**允许回投的目标工序**。
      ⛔ 措辞只说「已配置」不说「已限制投料」: Java 侧 `WorkflowReworkNodes` 只读 `data.isRework`,
         没有任何运行时消费者读 `reworkPolicy` —— 说它在拦料是一句代码给不出证据的话。
    -->
    <div v-if="isRework" class="rework-config nodrag" data-testid="rework-config">
      <div class="rework-config__line">
        <span class="rework-config__label">{{ t('production.workflow_ui.rework_allowed_targets') }}</span>
        <span
          class="rework-config__count"
          :class="{ 'is-empty': reworkTargetCount === 0 }"
          data-testid="rework-target-count"
        >{{ reworkTargetCount === 0 ? t('production.workflow_ui.rework_unconfigured') : t('production.workflow_ui.rework_selected_count', { count: reworkTargetCount }) }}</span>
      </div>
      <p v-if="reworkTargetCount === 0" class="rework-config__hint" data-testid="rework-missing-target">
        {{ t('production.workflow_ui.rework_missing_hint') }}
      </p>
      <!-- 与抽屉同一条纪律(owner 2026-09-01「说法太复杂了」): 卡片上只留结论, 推导在 types.ts。 -->
      <p class="rework-config__scope">{{ t('production.workflow_ui.rework_scope_note') }}</p>
      <CompatButton
        v-if="canWrite"
        size="small"
        type="primary"
        plain
        class="nodrag"
        data-testid="configure-rework"
        @click.stop="emit('configureRework')"
      >{{ t('production.workflow_ui.configure_rework') }}</CompatButton>
    </div>

    <!--
      副产选的是【物料】不是产品 SKU —— bom_recipe_items.material_type_id 是指向
      raw_material_types 的硬外键, 报工也按 materialTypeId 建 MaterialBatch。
      所以这里不能复用上面的 WorkflowSkuPicker(那份是产品档案)。
    -->
    <template v-if="isByproduct && canWrite">
      <CompatSelect
        v-if="byproductOptions.length > 0"
        class="nodrag nowheel sku-selector"
        data-testid="byproduct-material-select"
        :model-value="data.skuId"
        :placeholder="t('production.workflow_ui.byproduct_select_ph')"
        filterable
        size="small"
        :teleported="false"
        popper-class="nowheel nodrag"
        @change="(value) => emit('selectByproductSku', String(value ?? ''))"
      >
        <CompatOption
          v-for="option in byproductOptions"
          :key="option.id"
          :label="`${option.code ? `${option.code} — ` : ''}${option.name} · ${option.unit || '-'}`"
          :value="option.id"
        />
      </CompatSelect>
      <!--
        ⛔ 防呆规则 5(死胡同必须变成导航或解释): 档案里一个物料都没勾「这是副产」时,
        给的是解释 + 去处, 不是一个空下拉。这条判据继承自已删的 ByproductBindingDialog
        的「档案里没有副产标记时: 给出解释与去处, 而不是一个空下拉」。
      -->
      <!--
        ⛔ 防呆规则 5 升级 (2026-08-11): 原来这里是「去『仓库 → 物料档案』编辑该物料,
        勾上这是副产后再回来选」—— 那是把用户支去另一个页面, 而且那条路当时**走不通**:
        updateMaterialType 漏了 setIsByproduct, 用户照做勾完回来下拉还是空的。
        后端已修(同 PR); 这里进一步把它变成就地操作 —— 直接在画布上挑物料并标记, 不跳页。
      -->
      <div v-else class="byproduct-empty" data-testid="byproduct-material-empty">
        {{ t('production.workflow_ui.byproduct_empty_text') }}
        <CompatButton
          text
          type="primary"
          size="small"
          data-testid="byproduct-quick-mark"
          @click="emit('quickMarkByproduct')"
        >{{ t('production.workflow_ui.byproduct_quick_mark_btn') }}</CompatButton>
      </div>
    </template>

    <!--
      BOM 状态气泡 —— 只挂在成品 Cell 上, 内容来自原顶部黄色横幅。
      ⛔ 只在「需要用户动手」时出现(未建 BOM / 没配辅料包材 / 有草稿待生效);
         纯陈述性的差异不冒泡, 免得每个成品旁边都挂一颗没人看的气泡。
    -->
    <div
      v-if="bomStatusText"
      class="bom-status-bubble nodrag"
      data-testid="bom-status-bubble"
    >
      <span class="bom-status-bubble__text">{{ bomStatusText }}</span>
      <CompatButton
        v-if="bomStatusCanActivate"
        text
        type="primary"
        size="small"
        :loading="bomStatusActivating"
        data-testid="bom-status-bubble-activate"
        @click.stop="emit('activateBomDraft')"
      >{{ t('production.workflow_ui.activate') }}</CompatButton>
    </div>

    <div v-if="kind !== 'FINISHED_GOOD' && canWrite" class="node-actions nodrag">
      <CompatButton
        v-if="kind === 'RAW_MATERIAL' && data.skuId && !rawBindingEditing"
        text
        size="small"
        data-testid="change-raw-material"
        @click="rawBindingEditing = true"
      >{{ t('production.workflow_ui.change_raw_material') }}</CompatButton>
      <CompatButton size="small" text type="primary" @click="emit('addNext')">{{ t('production.workflow_ui.add_next_process') }}</CompatButton>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { Handle, Position } from '@vue-flow/core';
import {
  CompatButton,
  CompatInput,
  CompatOption,
  CompatOptionGroup,
  CompatSelect,
  CompatTag,
} from '@/components/compat';
import { PACK_OVERLAY_TARGET_HANDLE } from './bomOverlay';
import { matchesSearchText, usePinyinFilter } from './pinyinInitials';
import {
  filterRawMaterialsBySegment,
  type MaterialSegmentNode,
  type RawMaterialPickerOption,
} from './rawMaterialCatalog';
import WorkflowSkuPicker, { type WorkflowSkuPickerOption } from './WorkflowSkuPicker.vue';
import type { MaterialNodeData, ProductProcessNodeKind } from './types';
import { displayWorkflowSkuLabel, workflowMaterialName } from './workflowUnits';
import { useT } from '@/i18n-pilot/useT';

/**
 * 副产 cell 的可选物料 —— 来自**物料档案**(raw_material_types)按 isByproduct 标记筛出,
 * 不是产品档案。两者是不同的表, 别混。
 */
export interface ByproductMaterialOption {
  id: string;
  name: string;
  code?: string | null;
  unit?: string | null;
}

const { t } = useT();
const props = withDefaults(defineProps<{
  kind: Exclude<ProductProcessNodeKind, 'PROCESS'>;
  data: MaterialNodeData;
  selected?: boolean;
  canWrite: boolean;
  /** #8: 拖拽连线中源 cell 的类型；用于给非法目标 cell 灰化 */
  connectingFromKind?: '' | 'MATERIAL' | 'PROCESS';
  rawMaterialOptions: RawMaterialPickerOption[];
  rawMaterialSegments?: MaterialSegmentNode[];
  excludedRawMaterialIds?: string[];
  /**
   * #3 (Steve 定: BOM 原料优先、可加其他): 该产品 BOM 原辅料清单里出现过的
   * 原料 SKU id 集合 (RawMaterialType.id，与 BomRecipeItem.materialTypeId 同一业务
   * 键)。由父组件 ProductProcessWorkflowEditor 调用
   * GET /{factoryId}/bom/recipes/by-product/{productTypeId}/current 拿到后传下来 —— 该端口在
   * BomController 中已确认存在 (com.cretas.aims.controller.BomController
   * #getBomItems)，不需要走"接口缺失降级"分支。
   */
  bomRawMaterialIds?: string[];
  semiOptions: WorkflowSkuPickerOption[];
  finishedOptions: WorkflowSkuPickerOption[];
  /** 副产可选物料(按 isByproduct 标记筛出的物料档案, 不是产品 SKU)。 */
  byproductOptions?: ByproductMaterialOption[];
  /**
   * 这个成品的 BOM 状态气泡文案 —— 空串 = 不显示。
   * 内容原本在画布顶部的黄色横幅里, 但那里离它描述的 Cell 太远, 用户得来回找。
   */
  bomStatusText?: string;
  bomStatusCanActivate?: boolean;
  bomStatusActivating?: boolean;
  unitError?: string;
  validationError?: string;
  validationAttention?: boolean;
  /**
   * 已允许回投的目标工序数量 —— 只用于展示。
   * ⛔ 真值在各目标工序的 `reworkPolicy` 上(见 workflowReworkTargets.ts), 这里不存第二份。
   */
  reworkTargetCount?: number;
}>(), {
  reworkTargetCount: 0,
  connectingFromKind: '',
  bomRawMaterialIds: () => [],
  rawMaterialSegments: () => [],
  excludedRawMaterialIds: () => [],
  byproductOptions: () => [],
  bomStatusText: '',
  bomStatusCanActivate: false,
  bomStatusActivating: false,
  validationAttention: false,
});

// #8: 物料 Cell 只有在「工序拖向物料(产出)」且自身是半成品/成品时才是合法目标；
// 「物料拖向工序」时物料互相之间都非法 → 灰化。
const isValidConnectTarget = computed(() => props.connectingFromKind === 'PROCESS'
  && (props.kind === 'SEMI_FINISHED' || props.kind === 'FINISHED_GOOD'));
const isConnectDimmed = computed(() => !!props.connectingFromKind && !isValidConnectTarget.value);

const skuLabel = computed(() => {
  const code = props.data.skuCode || props.data.skuId;
  if (!code) return t('production.workflow_apply.not_selected');
  return displayWorkflowSkuLabel(code) || workflowMaterialName(props.data);
});

const emit = defineEmits<{
  addNext: [];
  selectRawSku: [skuId: string];
  selectByproductSku: [materialTypeId: string];
  /** 就地把某个原料标记成副产 —— 不再把用户支去物料档案页。 */
  quickMarkByproduct: [];
  /** 气泡上的「生效该草稿」—— 与顶部那颗按钮同一个动作。 */
  activateBomDraft: [];
  selectSku: [skuId: string];
  delete: [];
  editSku: [];
  /** 打开回料配置抽屉(基本信息 + 允许回投的目标工序)。 */
  configureRework: [];
}>();

const selectedRawSegmentPath = ref<string[]>([]);
const activeRawSegmentPath = ref<string[]>([]);
const rawSegmentSearch = ref('');
const rawBindingEditing = ref(false);
const materialNodeRef = ref<HTMLElement | null>(null);
const rawSegmentDropdownVisible = ref(false);
const rawSelectorRef = ref<{ blur: () => void } | null>(null);
const rawCandidateOptions = computed(() => filterRawMaterialsBySegment(
  props.rawMaterialOptions,
  props.rawMaterialSegments,
  selectedRawSegmentPath.value,
).filter((option) => (
  option.id === props.data.skuId || !props.excludedRawMaterialIds.includes(option.id)
)));
const showRawBindingPicker = computed(() => (
  props.kind === 'RAW_MATERIAL'
  && props.canWrite
  && (!props.data.skuId || rawBindingEditing.value)
));

interface SegmentEntry {
  code: string;
  label: string;
  fullLabel: string;
  path: string[];
  hasChildren: boolean;
}

function flattenSegments(nodes: MaterialSegmentNode[], parentPath: string[] = [], parentLabels: string[] = []): SegmentEntry[] {
  const result: SegmentEntry[] = [];
  for (const node of nodes) {
    const path = [...parentPath, node.segmentCode];
    const labels = [...parentLabels, node.segmentLabel];
    const hasChildren = Boolean(node.children?.length);
    result.push({
      code: node.segmentCode,
      label: node.segmentLabel,
      fullLabel: labels.join(' / '),
      path,
      hasChildren,
    });
    if (hasChildren) {
      result.push(...flattenSegments(node.children || [], path, labels));
    }
  }
  return result;
}

const allSegmentEntries = computed(() => flattenSegments(props.rawMaterialSegments));
const selectedRawSegmentLabel = computed(() => {
  if (!selectedRawSegmentPath.value.length) return '';
  const labels: string[] = [];
  let levelNodes = props.rawMaterialSegments;
  for (const code of selectedRawSegmentPath.value) {
    const match = levelNodes.find((item) => item.segmentCode === code);
    if (!match) break;
    labels.push(match.segmentLabel);
    levelNodes = match.children || [];
  }
  return labels.join(' / ');
});
const filteredSegmentEntries = computed(() => {
  const keyword = rawSegmentSearch.value.trim();
  if (!keyword) return allSegmentEntries.value;
  return allSegmentEntries.value.filter((entry) => (
    matchesSearchText(keyword, entry.fullLabel) || matchesSearchText(keyword, entry.code)
  ));
});
const segmentColumns = computed<MaterialSegmentNode[][]>(() => {
  const columns: MaterialSegmentNode[][] = [];
  if (props.rawMaterialSegments.length === 0) return columns;
  columns.push(props.rawMaterialSegments);
  let levelNodes = props.rawMaterialSegments;
  for (const code of activeRawSegmentPath.value) {
    const selected = levelNodes.find((item) => item.segmentCode === code);
    if (!selected?.children?.length) break;
    columns.push(selected.children);
    levelNodes = selected.children;
  }
  return columns;
});

function handleSelectRawSku(value: string): void {
  rawBindingEditing.value = false;
  emit('selectRawSku', value);
}

function toggleRawSegmentDropdown(visible?: boolean): void {
  const next = typeof visible === 'boolean' ? visible : !rawSegmentDropdownVisible.value;
  rawSegmentDropdownVisible.value = next;
  if (next && activeRawSegmentPath.value.length === 0 && selectedRawSegmentPath.value.length > 0) {
    activeRawSegmentPath.value = [...selectedRawSegmentPath.value];
  }
}

function closeRawSegmentDropdown(): void {
  rawSegmentDropdownVisible.value = false;
}

function clearRawSegmentPath(): void {
  selectedRawSegmentPath.value = [];
  activeRawSegmentPath.value = [];
  rawSegmentSearch.value = '';
  closeRawSegmentDropdown();
}

function selectRawSegmentAtLevel(levelIndex: number, node: MaterialSegmentNode): void {
  const nextPath = [...activeRawSegmentPath.value.slice(0, levelIndex), node.segmentCode];
  selectRawSegment(nextPath, Boolean(node.children?.length));
}

function selectRawSegment(path: string[], hasChildren: boolean): void {
  selectedRawSegmentPath.value = path;
  activeRawSegmentPath.value = path;
  if (!hasChildren) {
    rawSegmentSearch.value = '';
    closeRawSegmentDropdown();
  }
}

function handleDocumentPointerDown(event: PointerEvent): void {
  if (!rawSegmentDropdownVisible.value) return;
  const target = event.target;
  if (target instanceof Node && materialNodeRef.value?.contains(target)) return;
  closeRawSegmentDropdown();
}

function handleCloseAllDropdowns(): void {
  closeRawSegmentDropdown();
  rawSelectorRef.value?.blur();
}

onMounted(() => {
  document.addEventListener('pointerdown', handleDocumentPointerDown, true);
  window.addEventListener('workflow-close-dropdowns', handleCloseAllDropdowns);
});
onUnmounted(() => {
  document.removeEventListener('pointerdown', handleDocumentPointerDown, true);
  window.removeEventListener('workflow-close-dropdowns', handleCloseAllDropdowns);
});

defineExpose({
  toggleRawSegmentDropdown,
  closeRawSegmentDropdown,
  selectRawSegment,
  clearRawSegmentPath,
});

// #3 原料 Cell = BOM 原料优先、可加其他 (soft 约束，Steve 定：BOM 优先但不硬
// 禁其它)。把候选原料拆成「本产品 BOM 原料」+「其它原料」两组，BOM 组置顶,
// 两组各自独立跑拼音首字母搜索 (#2，复用 usePinyinFilter 共享 composable)。
const bomRawMaterialIdSet = computed(() => new Set(props.bomRawMaterialIds));
const bomRawOptions = computed(() => rawCandidateOptions.value
  .filter((option) => bomRawMaterialIdSet.value.has(option.id)));
const otherRawOptions = computed(() => rawCandidateOptions.value
  .filter((option) => !bomRawMaterialIdSet.value.has(option.id)));
// BOM 为空时不硬禁选其它原料 (fool-proof-design Rule 5: 不留死胡同)，只是不再
// 有"其它"和"BOM"的区分，组名相应改成「全部原料」避免暗示一个空的 BOM 分组。
const otherRawGroupLabel = computed(() => (bomRawOptions.value.length > 0
  ? t('production.workflow_ui.other_raw_group')
  : t('production.workflow_ui.all_raw_group')));

const bomRawFilter = usePinyinFilter(() => bomRawOptions.value, (option) => [option.name, option.code]);
const otherRawFilter = usePinyinFilter(() => otherRawOptions.value, (option) => [option.name, option.code]);

function handleRawFilter(query: string): void {
  bomRawFilter.handleFilter(query);
  otherRawFilter.handleFilter(query);
}

function handleRawVisibleChange(visible: boolean): void {
  bomRawFilter.handleVisibleChange(visible);
  otherRawFilter.handleVisibleChange(visible);
}

const filteredBomRawOptions = bomRawFilter.filtered;
const filteredOtherRawOptions = otherRawFilter.filtered;

/**
 * 副产标记(2026-08-07 阶段 2)。副产的 kind 仍是 SEMI_FINISHED —— 它走的是和
 * 主产出完全相同的图逻辑, 只在**展示**上区分。所以这里只改 label/mark/配色,
 * 不改 kind, 也不加任何分支逻辑。
 */
const isByproduct = computed(() => props.data?.isByproduct === true);
const isRework = computed(() => props.data?.isRework === true);
/**
 * 不良品标记（2026-09-01 owner 订正后加回）。与副产同一个套路：kind 仍是 SEMI_FINISHED,
 * 只改 label/mark/配色, 不加任何分支逻辑 —— 它就是一件要入库存着的产出物。
 * ⛔ 别把它做成「不入库」或「判废」, 那两个说法正是被否掉的东西。
 */
const isDefective = computed(() => props.data?.isDefective === true);

const kindLabel = computed(() => (isRework.value
  ? t('production.workflow_ui.cell_kind_rework')
  : isDefective.value
    ? t('production.workflow_ui.cell_kind_defective')
    : isByproduct.value ? t('production.workflow_ui.cell_kind_byproduct') : {
      RAW_MATERIAL: t('production.workflow_ui.cell_kind_raw'),
      SEMI_FINISHED: t('production.workflow_ui.cell_kind_semi'),
      FINISHED_GOOD: t('production.workflow_ui.cell_kind_finished'),
    }[props.kind]));

const kindMark = computed(() => (isRework.value
  ? '回'
  : isDefective.value
    ? '不'
    : isByproduct.value ? '副' : {
      RAW_MATERIAL: t('production.workflow_ui.cell_mark_raw'),
      SEMI_FINISHED: '半',
      FINISHED_GOOD: '成',
    }[props.kind]));
</script>

<style scoped>
.rework-config {
  margin-top: 8px; padding: 8px; border-radius: 7px;
  border: 1px solid #cdd8f0; background: #f6f8ff;
}
.rework-config__line { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.rework-config__label { color: #33499b; font-size: 11px; font-weight: 650; }
.rework-config__count { color: #33499b; font-size: 11px; font-weight: 700; }
.rework-config__count.is-empty { color: #b5590a; }
.rework-config__hint { margin: 6px 0 0; color: #667085; font-size: 11px; line-height: 1.5; }
.rework-config__scope { margin: 6px 0 6px; color: #667085; font-size: 11px; line-height: 1.5; }

/* BOM 状态气泡: 贴在成品 Cell 右上角外侧, 带一个指向 Cell 的小三角。
   position:absolute 依赖 .material-node 的 position:relative —— 那条是本次一并加的。 */
.bom-status-bubble {
  position: absolute;
  /* 放在 Cell **正上方** —— 原来贴右侧(left:100%)会正好撞上包材 Cell
     (Steve 实测: 成品的「还没建 BOM」黄框压在包材 Cell 上)。 */
  left: 0;
  bottom: 100%;
  margin-bottom: 8px;
  display: flex;
  align-items: center;
  gap: 4px;
  /* ⛔ 必须给**显式宽度**, 不能只写 max-width。
     position:absolute + left:100% 时, shrink-to-fit 的可用宽度 = 包含块宽度 - left 偏移
     = 210 - 210 = 0, 于是盒子塌成一个字宽, 中文被排成竖列。
     (2026-08-11 真机实测: 气泡确实渲染出来了, 但成了两条一字宽的竖条。) */
  width: 180px;
  padding: 4px 8px;
  border: 1px solid color-mix(in srgb, var(--cs-warning) 35%, #fff);
  border-radius: 6px;
  background: var(--cs-warning-soft);
  color: var(--cs-warning);
  font-size: 12px;
  line-height: 1.5;
  white-space: normal;
  z-index: 3;
}
.bom-status-bubble::before {
  /* 小三角改成朝下, 指向它描述的 Cell。 */
  content: '';
  position: absolute;
  top: 100%;
  left: 16px;
  border: 5px solid transparent;
  border-top-color: color-mix(in srgb, var(--cs-warning) 35%, #fff);
}
.bom-status-bubble__text { flex: 1; }

/* #8 拖拽连线视觉: 灰化非法目标 / 高亮合法目标 / handle 悬停显现. 仅 opacity/transform. */
/* 副产: 与主产出的绿色左条区分开(owner 要求颜色能分辨)。只改视觉, 不改任何图逻辑。 */
.material-node.byproduct { border-left-color: #dc6803; background: #fffcf5; }
.byproduct-empty {
  margin-top: 6px;
  padding: 7px 9px;
  border-radius: 6px;
  background: #fef0c7;
  color: #93370d;
  font-size: 11px;
  line-height: 1.5;
}
.material-node.byproduct .kind-mark { background: #fef0c7; color: #b54708; }
.material-node.byproduct .kind-label { color: #b54708; }
.material-node.defective { border-left-color: #d92d20; background: #fffbfa; }
.material-node.defective .kind-mark { background: #fee4e2; color: #b42318; }
.material-node.defective .kind-label { color: #b42318; }
.defective-note {
  margin: 6px 0 0;
  padding: 6px 8px;
  border-radius: 4px;
  background: #fef3f2;
  color: #912018;
  font-size: 12px;
  line-height: 1.5;
}
.material-node { transition: opacity 150ms ease, box-shadow 150ms ease; }
.material-node.wf-dim { opacity: 0.4; cursor: not-allowed; }
.material-node.wf-valid { box-shadow: 0 0 0 2px #1b65a8, 0 0 12px rgba(27, 101, 168, 0.35); }
.material-node.unit-error { box-shadow: 0 0 0 2px #f56c6c; }
.material-node.validation-error {
  border-color: #f56c6c;
  box-shadow: 0 0 0 2px rgba(245, 108, 108, 0.72), 0 6px 20px rgba(245, 108, 108, 0.2);
}
.material-node.validation-attention { animation: binding-attention-pulse 1.15s ease-in-out infinite; }
@keyframes binding-attention-pulse {
  0%, 100% { box-shadow: 0 0 0 2px rgba(245, 108, 108, 0.65), 0 6px 18px rgba(245, 108, 108, 0.16); }
  50% { box-shadow: 0 0 0 5px rgba(245, 108, 108, 0.22), 0 8px 26px rgba(245, 108, 108, 0.34); }
}
.unit-error-message {
  margin: 8px 0;
  padding: 6px 8px;
  color: #b42318;
  background: #fef3f2;
  border: 1px solid #fecdca;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.4;
}
.validation-error-message {
  display: flex; flex-direction: column; gap: 2px; margin: 8px 0 0; padding: 7px 8px;
  color: #b42318; background: #fef3f2; border: 1px solid #fecdca; border-radius: 7px;
  font-size: 11px; line-height: 1.4;
}
.validation-error-message strong { font-size: 12px; }
.material-node :deep(.vue-flow__handle) {
  width: 18px; height: 18px; opacity: 0.5; border-width: 3px;
  transform-origin: center;
  transition: opacity 150ms ease, transform 120ms ease;
}
.material-node:hover :deep(.vue-flow__handle),
.material-node.wf-valid :deep(.vue-flow__handle) { opacity: 1; }
.material-node :deep(.vue-flow__handle-left):hover {
  opacity: 1; transform: translate(-50%, -50%) scale(1.35);
}
.material-node :deep(.vue-flow__handle-right):hover {
  opacity: 1; transform: translate(50%, -50%) scale(1.35);
}
.material-node :deep(.vue-flow__handle.connectable) { cursor: var(--cretas-cursor-crosshair); }
.material-node.wf-dim :deep(.vue-flow__handle.connectable) { cursor: not-allowed; }
@media (prefers-reduced-motion: reduce) {
  .material-node, .material-node :deep(.vue-flow__handle) { transition: none; }
  .material-node.validation-attention { animation: none; }
}
/* Cell actions: hover/focus/selected reveal; touch devices keep them visible. */
.cell-delete {
  position: absolute; top: -10px; right: -10px; z-index: 5;
  padding: 2px 8px; font-size: 12px; line-height: 1.4;
  color: #fff; background: #f56c6c; border: none; border-radius: 12px;
  cursor: pointer; box-shadow: 0 2px 6px rgba(245, 108, 108, 0.4);
}
.cell-delete:hover { background: #f23c3c; }
.cell-delete, .quick-edit { opacity: 0; pointer-events: none; transition: opacity 120ms ease; }
.material-node:hover .cell-delete,
.material-node:hover .quick-edit,
.material-node:focus-within .cell-delete,
.material-node:focus-within .quick-edit,
.material-node.selected .cell-delete,
.material-node.selected .quick-edit { opacity: 1; pointer-events: auto; }
@media (hover: none) {
  .material-node .cell-delete, .material-node .quick-edit { opacity: 1; pointer-events: auto; }
}

.material-node {
  /* BOM 状态气泡用 left:100% 挂在 Cell 右侧外部, 需要这里做定位上下文。
     ⚠️ 这条以前不存在 —— 加气泡时我在注释里写了「已有」, 实际没有, grep 才发现。 */
  position: relative;
  width: 210px;
  padding: 12px;
  border: 1px solid #d8e4ef;
  border-left: 4px solid #67c23a;
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 2px 12px rgba(27, 101, 168, 0.08);
}
.material-node.selected { box-shadow: 0 0 0 2px rgba(64, 158, 255, 0.28); }
/* 原料=蓝灰, 半成品=绿(默认), 成品=紫 */
.material-node.kind-raw_material { border-left-color: #6b7c93; }
.material-node.kind-finished_good { border-left-color: #8b5cf6; }
.node-heading {
  display: grid; grid-template-columns: 28px minmax(0, 1fr) auto;
  grid-template-rows: 28px auto; align-items: center; column-gap: 8px; row-gap: 6px;
}
.heading-actions { display: flex; align-items: center; justify-content: flex-end; gap: 6px; }
.quick-edit {
  display: grid; place-items: center; width: 24px; height: 24px; flex: 0 0 auto;
  padding: 0; border: 1px solid #d8e4ef; border-radius: 6px; background: #fff;
  color: #1b65a8; cursor: pointer; font-size: 14px;
}
.quick-edit:hover { border-color: var(--cs-primary); background: #eef6ff; }
.kind-mark {
  display: grid; place-items: center; width: 28px; height: 28px; flex: 0 0 auto;
  border-radius: 7px; color: #2f8a3d; background: #edf9e8; font-size: 12px; font-weight: 700;
}
.kind-raw_material .kind-mark { color: #4a5b73; background: #eef1f6; }
.kind-finished_good .kind-mark { color: #7141d8; background: #f2ecff; }
.node-heading > * { min-width: 0; }
.kind-label { color: #7a8599; font-size: 11px; }
.material-name {
  grid-column: 1 / -1; color: #1a2332; font-size: 14px; font-weight: 650;
  line-height: 1.45; overflow-wrap: anywhere; word-break: normal;
}
.identity-row {
  display: flex; justify-content: space-between; gap: 8px; margin-top: 12px;
  padding: 8px; border-radius: 7px; background: #f7f9fc; font-size: 11px; color: #7a8599;
}
.identity-row strong {
  min-width: 0; flex: 1; overflow: hidden; color: #344054;
  text-align: right; text-overflow: ellipsis; white-space: nowrap;
}
.specification { margin-top: 6px; color: #7a8599; font-size: 11px; }
.raw-selector, .raw-category-filter-shell, .sku-selector { width: 100%; margin-top: 8px; }
.raw-category-filter-shell { position: relative; }
.raw-category-control { display: flex; align-items: center; position: relative; width: 100%; }
.raw-category-filter {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  width: 100%; height: 26px; padding: 0 24px 0 8px;
  border: 1px solid var(--cs-border); border-radius: var(--cs-radius-sm, 6px);
  background: var(--cs-surface); color: var(--cs-text);
  font-size: 12px; line-height: 1.4; cursor: pointer; text-align: left;
}
.raw-category-filter:hover,
.raw-category-filter.is-open { border-color: var(--cs-primary); }
.raw-category-filter.is-empty .raw-category-filter__label { color: var(--cs-muted); }
.raw-category-filter__label { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.raw-category-filter__caret { flex: none; color: var(--cs-muted); font-size: 11px; }
.raw-category-clear {
  position: absolute; right: 6px; top: 50%; transform: translateY(-50%);
  width: 16px; height: 16px; padding: 0; border: 0; border-radius: 50%;
  background: transparent; color: var(--cs-muted); font-size: 12px; line-height: 1; cursor: pointer;
}
.raw-category-clear:hover { color: var(--cs-text); background: var(--cs-surface-subtle); }
.workflow-raw-segment-popper {
  position: absolute; top: calc(100% + 4px); left: 0; z-index: 40;
  min-width: 100%; padding: 6px;
  border: 1px solid var(--cs-border); border-radius: var(--cs-radius-sm, 6px);
  background: var(--cs-surface); box-shadow: var(--cs-shadow-overlay);
}
.raw-segment-search { margin-bottom: 6px; }
.raw-segment-search-list { max-height: 220px; overflow-y: auto; display: flex; flex-direction: column; }
.raw-segment-columns { display: flex; max-height: 220px; }
.raw-segment-col {
  display: flex; flex-direction: column; min-width: 112px; max-height: 220px; overflow-y: auto;
}
.raw-segment-col + .raw-segment-col { border-left: 1px solid var(--cs-border); padding-left: 4px; margin-left: 4px; }
.raw-segment-item {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  width: 100%; padding: 5px 8px; border: 0; border-radius: 4px; background: transparent;
  color: var(--cs-text); font-size: 12px; line-height: 1.4; text-align: left; cursor: pointer; white-space: nowrap;
}
.raw-segment-item:hover,
.raw-segment-item.is-active { background: var(--cs-surface-subtle); color: var(--cs-primary); }
.raw-segment-item.is-selected { color: var(--cs-primary); font-weight: 600; }
.raw-segment-empty { padding: 8px; color: var(--cs-muted); font-size: 12px; text-align: center; }
.raw-selector :deep(button),
.sku-selector :deep(button) { width: 100%; }
.node-actions { display: flex; justify-content: flex-end; align-items: center; gap: 6px; margin-top: 6px; }
/* #3 BOM 为空时的提示 (fool-proof-design Rule 5: 不留死胡同, 给出下一步动作) */
.bom-hint {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 8px;
  padding: 6px 8px; border-radius: 7px; background: #fdf6ec; color: #b88230; font-size: 11px; line-height: 1.4;
}
.bom-hint-link {
  color: #1b65a8; font-weight: 650; text-decoration: none; cursor: pointer;
  background: none; border: none; padding: 0; font-size: inherit; font-family: inherit;
}
.bom-hint-link:hover { text-decoration: underline; }
</style>
