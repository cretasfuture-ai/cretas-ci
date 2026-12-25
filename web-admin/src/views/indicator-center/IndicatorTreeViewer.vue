<template>
  <div class="tree-viewer">
    <div class="toolbar">
      <CompatInput
        v-model="searchKey"
        placeholder="搜索指标名/编码"
        clearable
        size="small"
        prefix-icon="i-lucide-search"
        class="search-input"
      />
      <CompatButton icon="i-lucide-refresh-cw" size="small" @click="loadTree">刷新</CompatButton>
      <CompatButton icon="i-lucide-chevrons-down" size="small" @click="expandAll">展开</CompatButton>
      <CompatButton icon="i-lucide-chevrons-up" size="small" @click="collapseAll">折叠</CompatButton>
    </div>

    <div v-if="loading" class="loading-block">
      <CompatSkeleton :rows="8" />
    </div>

    <CompatEmpty
      v-else-if="treeData.length === 0"
      :image-size="80"
      description="暂无指标树数据"
    />

    <div v-else class="tree-wrapper" role="tree">
      <div
        v-for="item in visibleRows"
        :key="item.node.nodeId"
        class="tree-row"
        role="treeitem"
        :aria-expanded="item.hasChildren ? item.isExpanded : undefined"
        :style="{ paddingLeft: `${item.depth * 18 + 6}px` }"
        @click="onNodeClick(item.node)"
      >
        <button
          v-if="item.hasChildren"
          type="button"
          class="tree-toggle"
          :aria-label="item.isExpanded ? t('common.compatTable.collapse') : t('common.compatTable.expand')"
          @click.stop="toggleNode(item.node.nodeId)"
        >
          <CompatIcon :icon="item.isExpanded ? 'i-lucide-chevron-down' : 'i-lucide-chevron-right'" :size="14" />
        </button>
        <span v-else class="tree-toggle-placeholder" />
        <div class="tree-node" :class="alertClass(item.node.alertLevel)">
          <span class="node-name">{{ item.node.name }}</span>
          <span class="node-code">{{ item.node.code }}</span>
          <CompatTag v-if="item.node.weight" size="small" type="info" effect="plain">
            权重 {{ item.node.weight }}
          </CompatTag>
          <CompatTag v-if="item.node.valueHidden" size="small" type="info" effect="plain" class="node-hidden-tag">
            无权限查看
          </CompatTag>
          <span v-else-if="hasValue(item.node)" class="node-value" :class="`value-${alertLevelClass(item.node.alertLevel)}`">
            {{ formatValue(item.node.lastValue) }}{{ item.node.unit || '' }}
          </span>
          <CompatTag
            v-if="item.node.alertLevel"
            :type="alertTagType(item.node.alertLevel)"
            size="small"
            effect="dark"
            class="node-alert-tag"
          >
            {{ alertText(item.node.alertLevel) }}
          </CompatTag>
          <CompatButton
            link
            type="primary"
            size="small"
            class="node-detail-btn"
            @click.stop="emit('select', item.node.code)"
          >
            详情
          </CompatButton>
        </div>
      </div>
    </div>

    <!-- 树统计信息 — Sprint 11 BI deep-audit Finding-3 P2 fix:
         old labels (正常/关注/告警) misleading because tree API doesn't carry alertLevel.
         use honest 已计算/未计算 based on lastValue presence. -->
    <div v-if="!loading && treeData.length > 0" class="tree-stats">
      <span>共 {{ totalNodes }} 个节点 / {{ maxDepth }} 层深度</span>
      <span class="stats-divider">|</span>
      <span>
        <span class="dot dot-green" /> 已计算 {{ valueStats.computed }}
        <span class="dot dot-yellow" /> 待配置 {{ valueStats.uncomputed }}
        <template v-if="valueStats.hidden"> · 无权限查看 {{ valueStats.hidden }}</template>
      </span>
      <CompatTooltip
        content="树视图节点状态显示数据可用性 (已计算 vs 待配置). 红黄绿告警状态见'指标列表'视图各 card."
        placement="top"
      >
        <CompatIcon icon="i-lucide-info" class="stats-hint" />
      </CompatTooltip>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * IndicatorTreeViewer — 指标树形展示 (递归).
 *
 * 用 Element Plus el-tree 渲染. 父子关系由后端 IndicatorTreeNodeResponse.children 提供.
 * 点击节点 emit 'select' 到父组件 (Dashboard).
 */
import { ref, computed, onMounted } from 'vue';
import { useT } from '@/i18n-pilot/useT';
import {
  CompatButton,
  CompatEmpty,
  CompatIcon,
  CompatInput,
  CompatSkeleton,
  CompatTag,
  CompatTooltip,
} from '@/components/compat';
import { getIndicatorTree, type IndicatorTreeNodeResponse } from '@/api/indicator';

interface Props {
  factoryId: string;
}

const props = defineProps<Props>();
const emit = defineEmits<{
  (e: 'select', code: string): void;
}>();

const { t } = useT();
const treeData = ref<IndicatorTreeNodeResponse[]>([]);
const loading = ref(false);
const searchKey = ref('');
const expandedIds = ref<Set<string>>(new Set());

async function loadTree() {
  loading.value = true;
  try {
    treeData.value = await getIndicatorTree(props.factoryId);
  } catch (e) {
    console.warn('[IndicatorTreeViewer] load failed:', e);
    treeData.value = [];
  } finally {
    loading.value = false;
  }
}

function matchesSearch(node: IndicatorTreeNodeResponse, keyword: string): boolean {
  if (!keyword) return true;
  const name = String(node.name || '').toLowerCase();
  const code = String(node.code || '').toLowerCase();
  return name.includes(keyword) || code.includes(keyword);
}

function subtreeMatches(node: IndicatorTreeNodeResponse, keyword: string): boolean {
  if (!keyword) return true;
  if (matchesSearch(node, keyword)) return true;
  return Boolean(node.children?.some((child) => subtreeMatches(child, keyword)));
}

const visibleRows = computed(() => {
  const keyword = searchKey.value.trim().toLowerCase();
  const rows: Array<{
    node: IndicatorTreeNodeResponse;
    depth: number;
    hasChildren: boolean;
    isExpanded: boolean;
  }> = [];
  const walk = (nodes: IndicatorTreeNodeResponse[], depth: number) => {
    for (const node of nodes) {
      if (keyword && !subtreeMatches(node, keyword)) continue;
      const children = node.children ?? [];
      const hasChildren = children.length > 0;
      const isExpanded = Boolean(keyword) || expandedIds.value.has(node.nodeId);
      rows.push({ node, depth, hasChildren, isExpanded });
      if (hasChildren && isExpanded) walk(children, depth + 1);
    }
  };
  walk(treeData.value, 0);
  return rows;
});

function toggleNode(nodeId: string) {
  const next = new Set(expandedIds.value);
  if (next.has(nodeId)) next.delete(nodeId);
  else next.add(nodeId);
  expandedIds.value = next;
}

function onNodeClick(data: IndicatorTreeNodeResponse) {
  emit('select', data.code);
}

function expandAll() {
  const next = new Set<string>();
  const walk = (nodes: IndicatorTreeNodeResponse[]) => {
    nodes.forEach((n) => {
      if (n.children?.length) {
        next.add(n.nodeId);
        walk(n.children);
      }
    });
  };
  walk(treeData.value);
  expandedIds.value = next;
}

function collapseAll() {
  expandedIds.value = new Set();
}

// ============ 统计信息 ============

const flatNodes = computed((): IndicatorTreeNodeResponse[] => {
  const out: IndicatorTreeNodeResponse[] = [];
  const walk = (nodes: IndicatorTreeNodeResponse[]) => {
    nodes.forEach(n => {
      out.push(n);
      if (n.children?.length) walk(n.children);
    });
  };
  walk(treeData.value);
  return out;
});

const totalNodes = computed(() => flatNodes.value.length);
const maxDepth = computed(() => {
  if (flatNodes.value.length === 0) return 0;
  return Math.max(...flatNodes.value.map(n => n.depth)) + 1;
});

const alertCounts = computed(() => {
  const counts = { green: 0, yellow: 0, red: 0 };
  flatNodes.value.forEach(n => {
    if (n.alertLevel === 'GREEN') counts.green++;
    else if (n.alertLevel === 'YELLOW') counts.yellow++;
    else if (n.alertLevel === 'RED') counts.red++;
  });
  return counts;
});

// Sprint 11 BI deep-audit Finding-3 P2 fix: tree node alertLevel is always null,
// so use hasValue (lastValue presence) for honest 已计算/待配置 stats.
const valueStats = computed(() => {
  let computedCount = 0;
  let uncomputed = 0;
  let hidden = 0;
  flatNodes.value.forEach(n => {
    // 按权限没给数值的不算「待配置」(那是在说没配, 不如实)
    if (n.valueHidden) hidden++;
    else if (hasValue(n)) computedCount++;
    else uncomputed++;
  });
  return { computed: computedCount, uncomputed, hidden };
});

// ============ helpers ============

function hasValue(d: IndicatorTreeNodeResponse): boolean {
  return d.lastValue !== null && d.lastValue !== undefined;
}

function formatValue(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—';
  if (Math.abs(v) < 1000) {
    return Number.isInteger(v) ? v.toString() : v.toFixed(2);
  }
  return v.toLocaleString('zh-CN', { maximumFractionDigits: 2 });
}

function alertLevelClass(level: string | null | undefined): string {
  if (!level) return 'neutral';
  return level.toLowerCase();
}

function alertClass(level: string | null | undefined): string {
  return `node-${alertLevelClass(level)}`;
}

function alertTagType(level: string): 'success' | 'warning' | 'danger' | 'info' {
  switch (level) {
    case 'GREEN': return 'success';
    case 'YELLOW': return 'warning';
    case 'RED': return 'danger';
    default: return 'info';
  }
}

function alertText(level: string): string {
  return level === 'GREEN' ? '正常' : level === 'YELLOW' ? '关注' : level === 'RED' ? '告警' : level;
}

onMounted(() => {
  loadTree();
});

defineExpose({ loadTree });
</script>

<style scoped>
.tree-viewer {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.search-input {
  flex: 1;
  max-width: 280px;
}

.tree-wrapper {
  max-height: 560px;
  overflow-y: auto;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 4px;
  padding: 8px;
}

.tree-row {
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
  border-radius: 4px;
  padding: 4px 6px;
}

.tree-row:hover {
  background: var(--cs-surface-subtle);
}

.tree-toggle,
.tree-toggle-placeholder {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.tree-toggle {
  border: 0;
  background: transparent;
  color: var(--cs-muted);
  cursor: pointer;
  padding: 0;
}

.tree-node {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 2px 0;
}

.node-name {
  font-weight: 500;
  color: var(--el-text-color-primary);
}

.node-code {
  font-size: 11px;
  color: var(--el-text-color-secondary);
  font-family: var(--el-font-family-monospace, monospace);
  background: var(--el-fill-color-lighter);
  padding: 1px 4px;
  border-radius: 2px;
}

.node-value {
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  margin-left: auto;
}

.value-green { color: var(--el-color-success); }
.value-yellow { color: var(--el-color-warning); }
.value-red { color: var(--el-color-danger); }
.value-neutral { color: var(--el-text-color-regular); }

.node-alert-tag {
  flex-shrink: 0;
}

.node-detail-btn {
  flex-shrink: 0;
  padding: 0 4px;
}

.loading-block {
  padding: 16px;
}

.tree-stats {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  padding: 8px 12px;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}

.stats-hint {
  margin-left: 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  cursor: help;
}

.stats-divider {
  color: var(--el-border-color);
}

.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin: 0 4px 0 8px;
  vertical-align: middle;
}

.dot-green { background: var(--el-color-success); }
.dot-yellow { background: var(--el-color-warning); }
.dot-red { background: var(--el-color-danger); }
</style>
