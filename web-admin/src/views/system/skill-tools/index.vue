<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { useSystemFeedback } from '../systemFeedback';
import {
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatDivider,
  CompatDrawer,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatSelect,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTabPane,
  CompatTabs,
  CompatTag,
} from '@/components/compat';
import { handleCatchError } from '@/utils/errorToast';
import {
  listSkills, getSkillDetail, createSkill, toggleSkill, deleteSkill,
  getRecommendations, getPatterns,
  type SkillInfo, type SkillRecommendation, type CoOccurrence, type ToolSequence
} from '@/api/governance';

const authStore = useAuthStore();
const { notify, confirmBox } = useSystemFeedback();
const factoryId = computed(() => authStore.factoryId);

// ============ Skills Tab ============
const loading = ref(false);
const skills = ref<SkillInfo[]>([]);
const searchKeyword = ref('');
const activeTab = ref('skills');

const filteredSkills = computed(() => {
  if (!searchKeyword.value) return skills.value;
  const kw = searchKeyword.value.toLowerCase();
  return skills.value.filter(s =>
    s.name.toLowerCase().includes(kw) ||
    s.displayName.toLowerCase().includes(kw) ||
    (s.description || '').toLowerCase().includes(kw)
  );
});

// ============ Detail Drawer ============
const drawerVisible = ref(false);
const selectedSkill = ref<SkillInfo | null>(null);

// ============ Create Dialog ============
const createDialogVisible = ref(false);
const createForm = ref({
  name: '',
  displayName: '',
  tools: '',
  triggers: '',
  description: '',
  category: 'operations'
});

// ============ Recommendations Tab ============
const recommendations = ref<SkillRecommendation[]>([]);
const recLoading = ref(false);
const recDays = ref(30);

// ============ Patterns Tab ============
const patterns = ref<{ co_occurrences: CoOccurrence[]; sequences: ToolSequence[] }>({
  co_occurrences: [], sequences: []
});
const patLoading = ref(false);
const patDays = ref(30);

// ============ 初始化 ============
onMounted(() => {
  loadSkills();
});

// ============ Skills ============
async function loadSkills() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await listSkills(factoryId.value);
    if (res.success && res.data) {
      skills.value = res.data;
    }
  } catch (e) {
    // UX polish (2026-05-20): interceptor handles 4xx/5xx with backend message;
    // fallback only for network errors (避免双 toast).
    handleCatchError(e, '加载 Skill 列表失败');
  } finally {
    loading.value = false;
  }
}

function openDetail(skill: SkillInfo) {
  selectedSkill.value = skill;
  drawerVisible.value = true;
}

async function handleToggle(skill: SkillInfo, enabled: boolean) {
  if (!factoryId.value) return;
  try {
    const res = await toggleSkill(factoryId.value, skill.name, enabled);
    if (res.success) {
      notify.success(`Skill "${skill.displayName}" 已${enabled ? '启用' : '禁用'}`);
      loadSkills();
    } else {
      notify.error(res.message || '操作失败');
    }
  } catch (e) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[操作失败]', e);
  }
}

async function handleDelete(skill: SkillInfo) {
  if (!factoryId.value) return;
  if (skill.source !== 'database') {
    notify.warning('仅数据库来源的 Skill 可删除');
    return;
  }
  try {
    await confirmBox(`确定删除 Skill "${skill.displayName}"？`, '确认删除', { type: 'warning' });
    const res = await deleteSkill(factoryId.value, skill.name);
    if (res.success) {
      notify.success('删除成功');
      loadSkills();
    } else {
      notify.error(res.message || '删除失败');
    }
  } catch {
    // cancelled
  }
}

async function handleCreate() {
  if (!factoryId.value) return;
  const tools = createForm.value.tools.split(',').map(t => t.trim()).filter(Boolean);
  const triggers = createForm.value.triggers ? createForm.value.triggers.split(',').map(t => t.trim()).filter(Boolean) : undefined;
  if (!createForm.value.name?.trim()) {
    notify.warning('请填写 Skill 名称');
    return;
  }
  if (tools.length === 0) {
    notify.warning('请填写工具列表 (逗号分隔)');
    return;
  }
  try {
    const res = await createSkill(factoryId.value, {
      name: createForm.value.name,
      displayName: createForm.value.displayName || undefined,
      tools,
      triggers,
      description: createForm.value.description || undefined,
      category: createForm.value.category
    });
    if (res.success) {
      notify.success('Skill 创建成功');
      createDialogVisible.value = false;
      resetCreateForm();
      loadSkills();
    } else {
      notify.error(res.message || '创建失败');
    }
  } catch (e) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', e);
  }
}

function resetCreateForm() {
  createForm.value = { name: '', displayName: '', tools: '', triggers: '', description: '', category: 'operations' };
}

// ============ Recommendations ============
async function loadRecommendations() {
  if (!factoryId.value) return;
  recLoading.value = true;
  try {
    const res = await getRecommendations(factoryId.value, recDays.value);
    if (res.success && res.data) {
      recommendations.value = res.data;
    }
  } catch (e) {
    // UX polish (2026-05-20): interceptor handles 4xx/5xx with backend message;
    // fallback only for network errors (避免双 toast).
    handleCatchError(e, '加载推荐失败');
  } finally {
    recLoading.value = false;
  }
}

async function adoptRecommendation(rec: SkillRecommendation) {
  if (!factoryId.value) return;
  try {
    const res = await createSkill(factoryId.value, {
      name: rec.suggestedName,
      displayName: rec.suggestedDisplayName,
      tools: rec.tools,
      triggers: rec.suggestedTriggers,
      description: rec.reason,
      category: 'auto-composed'
    });
    if (res.success) {
      notify.success(`Skill "${rec.suggestedDisplayName}" 创建成功`);
      loadRecommendations();
      loadSkills();
    } else {
      notify.error(res.message || '创建失败');
    }
  } catch (e) {
    // Interceptor shows specific toast; dedupe fallback
    console.error('[失败]', e);
  }
}

// ============ Patterns ============
async function loadPatterns() {
  if (!factoryId.value) return;
  patLoading.value = true;
  try {
    const res = await getPatterns(factoryId.value, patDays.value);
    if (res.success && res.data) {
      patterns.value = res.data;
    }
  } catch (e) {
    // UX polish (2026-05-20): interceptor handles 4xx/5xx with backend message;
    // fallback only for network errors (避免双 toast).
    handleCatchError(e, '加载模式失败');
  } finally {
    patLoading.value = false;
  }
}

function onTabChange(tab: string | number) {
  if (tab === 'recommendations' && recommendations.value.length === 0) {
    loadRecommendations();
  } else if (tab === 'patterns' && patterns.value.co_occurrences.length === 0) {
    loadPatterns();
  }
}

function sourceLabel(source: string) {
  if (source?.startsWith('database')) return '数据库';
  if (source?.startsWith('file')) return '文件';
  return '内置';
}

function sourceType(source: string) {
  if (source?.startsWith('database')) return 'warning';
  if (source?.startsWith('file')) return '';
  return 'info';
}

function confidenceColor(score: number) {
  if (score >= 0.8) return '#67c23a';
  if (score >= 0.5) return '#e6a23c';
  return '#f56c6c';
}
</script>

<template>
  <div class="page-container">
    <CompatTabs v-model="activeTab" @tab-change="onTabChange">
      <!-- ========== Tab 1: Skill 列表 ========== -->
      <CompatTabPane label="Skill 管理" name="skills">
        <UCard>
          <template #header>
            <div class="card-header">
              <div class="search-area">
                <CompatInput
                  v-model="searchKeyword"
                  placeholder="搜索 Skill 名称/描述..."
                  prefix-icon="i-lucide-search"
                  clearable
                  style="width: 300px"
                />
                <CompatButton icon="i-lucide-refresh-cw" @click="loadSkills">刷新</CompatButton>
              </div>
              <CompatButton type="primary" icon="i-lucide-plus" @click="createDialogVisible = true">
                创建 Skill
              </CompatButton>
            </div>
          </template>

          <CompatTable :data="filteredSkills" :loading="loading" stripe empty-text="暂无 Skill">
            <CompatTableColumn prop="displayName" label="名称" min-width="140">
              <template #default="{ row }">
                <div>
                  <strong>{{ row.displayName }}</strong>
                  <div style="color: var(--cs-muted); font-size: 12px">{{ row.name }}</div>
                </div>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="工具" min-width="200">
              <template #default="{ row }">
                <CompatTag v-for="tool in (row.tools || []).slice(0, 3)" :key="tool" size="small" style="margin: 2px">
                  {{ tool }}
                </CompatTag>
                <CompatTag v-if="(row.tools || []).length > 3" size="small" type="info" style="margin: 2px">
                  +{{ row.tools.length - 3 }}
                </CompatTag>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="来源" width="90" align="center">
              <template #default="{ row }">
                <CompatTag :type="sourceType(row.source)" size="small">{{ sourceLabel(row.source) }}</CompatTag>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="版本" prop="version" width="70" align="center" />
            <CompatTableColumn label="启用" width="70" align="center">
              <template #default="{ row }">
                <CompatSwitch
                  v-model="row.enabled"
                  :disabled="!row.source?.startsWith('database')"
                  @change="(val) => handleToggle(row, Boolean(val))"
                  size="small"
                />
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="操作" width="120" fixed="right" align="center">
              <template #default="{ row }">
                <CompatButton type="primary" link icon="i-lucide-eye" @click="openDetail(row)">详情</CompatButton>
                <CompatButton
                  v-if="row.source?.startsWith('database')"
                  type="danger" link icon="i-lucide-trash"
                  @click="handleDelete(row)"
                >删除</CompatButton>
              </template>
            </CompatTableColumn>
          </CompatTable>
        </UCard>
      </CompatTabPane>

      <!-- ========== Tab 2: 自动推荐 ========== -->
      <CompatTabPane label="自动推荐" name="recommendations">
        <UCard>
          <template #header>
            <div class="card-header">
              <div class="search-area">
                <span style="margin-right: 8px">回溯天数:</span>
                <CompatInputNumber v-model="recDays" :min="7" :max="90" :step="7" :value-on-clear="30" style="width: 120px" />
                <CompatButton icon="i-lucide-refresh-cw" @click="loadRecommendations" style="margin-left: 12px">分析</CompatButton>
              </div>
              <CompatTag type="info">基于 tool_call_records 共现挖掘</CompatTag>
            </div>
          </template>

          <CompatTable :data="recommendations" :loading="recLoading" stripe empty-text="暂无推荐">
            <CompatTableColumn prop="suggestedDisplayName" label="推荐名称" min-width="160" />
            <CompatTableColumn label="包含工具" min-width="220">
              <template #default="{ row }">
                <CompatTag v-for="tool in row.tools" :key="tool" size="small" style="margin: 2px">{{ tool }}</CompatTag>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="证据" width="80" align="center">
              <template #default="{ row }">{{ row.evidenceCount }}次</template>
            </CompatTableColumn>
            <CompatTableColumn label="置信度" width="90" align="center">
              <template #default="{ row }">
                <span :style="{ color: confidenceColor(row.confidenceScore), fontWeight: 'bold' }">
                  {{ (row.confidenceScore * 100).toFixed(0) }}%
                </span>
              </template>
            </CompatTableColumn>
            <CompatTableColumn prop="reason" label="原因" min-width="180" show-overflow-tooltip />
            <CompatTableColumn label="状态" width="100" align="center">
              <template #default="{ row }">
                <CompatTag v-if="row.alreadyCoveredBySkill" type="info" size="small">已覆盖</CompatTag>
                <CompatTag v-else type="success" size="small">可创建</CompatTag>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="操作" width="100" fixed="right" align="center">
              <template #default="{ row }">
                <CompatButton
                  v-if="!row.alreadyCoveredBySkill"
                  type="primary" link size="small"
                  @click="adoptRecommendation(row)"
                >采纳</CompatButton>
              </template>
            </CompatTableColumn>
          </CompatTable>
        </UCard>
      </CompatTabPane>

      <!-- ========== Tab 3: 共现模式 ========== -->
      <CompatTabPane label="共现模式" name="patterns">
        <UCard>
          <template #header>
            <div class="card-header">
              <div class="search-area">
                <span style="margin-right: 8px">回溯天数:</span>
                <CompatInputNumber v-model="patDays" :min="7" :max="90" :step="7" :value-on-clear="30" style="width: 120px" />
                <CompatButton icon="i-lucide-refresh-cw" @click="loadPatterns" style="margin-left: 12px">分析</CompatButton>
              </div>
            </div>
          </template>

          <h4 style="margin: 0 0 12px">工具共现 ({{ patterns.co_occurrences.length }} 组)</h4>
          <CompatTable :data="patterns.co_occurrences" :loading="patLoading" stripe empty-text="暂无数据" style="margin-bottom: 24px">
            <CompatTableColumn prop="toolA" label="工具 A" min-width="180" />
            <CompatTableColumn prop="toolB" label="工具 B" min-width="180" />
            <CompatTableColumn label="共现会话数" prop="sessionCount" width="120" align="center" />
            <CompatTableColumn label="支持率" width="100" align="center">
              <template #default="{ row }">{{ (row.supportRate * 100).toFixed(1) }}%</template>
            </CompatTableColumn>
          </CompatTable>

          <h4 style="margin: 0 0 12px">有序序列 ({{ patterns.sequences.length }} 组)</h4>
          <CompatTable :data="patterns.sequences" :loading="patLoading" stripe empty-text="暂无数据">
            <CompatTableColumn label="工具序列" min-width="300">
              <template #default="{ row }">
                <span v-for="(tool, idx) in row.tools" :key="idx">
                  <CompatTag size="small">{{ tool }}</CompatTag>
                  <span v-if="Number(idx) < row.tools.length - 1" style="margin: 0 4px; color: var(--cs-muted)"> → </span>
                </span>
              </template>
            </CompatTableColumn>
            <CompatTableColumn label="出现次数" prop="occurrences" width="100" align="center" />
            <CompatTableColumn label="平均耗时" width="100" align="center">
              <template #default="{ row }">{{ row.avgTotalTimeMs.toFixed(0) }}ms</template>
            </CompatTableColumn>
          </CompatTable>
        </UCard>
      </CompatTabPane>
    </CompatTabs>

    <!-- ========== Detail Drawer ========== -->
    <CompatDrawer v-model="drawerVisible" title="Skill 详情" size="480px" direction="rtl">
      <template v-if="selectedSkill">
        <CompatDescriptions :column="1" border>
          <CompatDescriptionsItem label="名称">{{ selectedSkill.name }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="显示名称">{{ selectedSkill.displayName }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="描述">{{ selectedSkill.description || '无' }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="来源">
            <CompatTag :type="sourceType(selectedSkill.source)" size="small">{{ sourceLabel(selectedSkill.source) }}</CompatTag>
            <span style="margin-left: 8px; color: var(--cs-muted)">{{ selectedSkill.source }}</span>
          </CompatDescriptionsItem>
          <CompatDescriptionsItem label="版本">{{ selectedSkill.version }}</CompatDescriptionsItem>
          <CompatDescriptionsItem label="执行图">{{ selectedSkill.hasExecutionGraph ? '有' : '无' }}</CompatDescriptionsItem>
        </CompatDescriptions>

        <CompatDivider>包含工具 ({{ selectedSkill.tools?.length || 0 }})</CompatDivider>
        <div class="tag-group">
          <CompatTag v-for="tool in selectedSkill.tools" :key="tool" style="margin: 4px">{{ tool }}</CompatTag>
        </div>

        <CompatDivider>触发词 ({{ selectedSkill.triggers?.length || 0 }})</CompatDivider>
        <div class="tag-group">
          <CompatTag v-for="trigger in selectedSkill.triggers" :key="trigger" type="success" style="margin: 4px">
            {{ trigger }}
          </CompatTag>
        </div>
      </template>
    </CompatDrawer>

    <!-- ========== Create Dialog ========== -->
    <CompatDialog v-model="createDialogVisible" title="创建 Skill" width="520px" :close-on-click-modal="false">
      <CompatForm :model="createForm" label-width="100px">
        <CompatFormItem label="名称" required>
          <CompatInput v-model="createForm.name" placeholder="slug 格式，如 material-quality-combo" />
        </CompatFormItem>
        <CompatFormItem label="显示名称">
          <CompatInput v-model="createForm.displayName" placeholder="如：库存质检联查（可留空自动生成）" />
        </CompatFormItem>
        <CompatFormItem label="工具列表" required>
          <CompatInput v-model="createForm.tools" placeholder="逗号分隔，如 material_batch_query,quality_check_query" type="textarea" :rows="2" />
        </CompatFormItem>
        <CompatFormItem label="触发词">
          <CompatInput v-model="createForm.triggers" placeholder="逗号分隔（可留空自动生成）" />
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput v-model="createForm.description" placeholder="Skill 功能描述" type="textarea" :rows="2" />
        </CompatFormItem>
        <CompatFormItem label="分类">
          <CompatSelect v-model="createForm.category" style="width: 100%">
            <CompatOption label="运营" value="operations" />
            <CompatOption label="分析" value="analytics" />
            <CompatOption label="告警" value="alerting" />
            <CompatOption label="报表" value="reporting" />
            <CompatOption label="自动组合" value="auto-composed" />
          </CompatSelect>
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="createDialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" @click="handleCreate">创建</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<style scoped>
.page-container {
  padding: 20px;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.search-area {
  display: flex;
  align-items: center;
  gap: 8px;
}
.tag-group {
  display: flex;
  flex-wrap: wrap;
}
</style>
