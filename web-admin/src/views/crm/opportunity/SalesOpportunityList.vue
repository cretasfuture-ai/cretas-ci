<!--
  Sprint 7 wave 2 T4 — 销售商机 列表视图 (2026-05-20).

  Path: Canvas → CRM → 商机
  Backend: SalesOpportunityController @ /api/mobile/{factoryId}/sales-opportunity

  防呆 R3: stage CompatSelect dropdown (+ 转化率 hint per option)
  防呆 R5: empty list → "新增商机" button (router-style flow)
-->
<template>
  <div class="sales-opportunity-list">
    <div class="page-header">
      <h2>销售商机管理</h2>
      <div class="header-actions">
        <CompatButton type="primary" icon="i-lucide-plus" @click="openCreate">
          新增商机
        </CompatButton>
        <CompatButton icon="i-lucide-bar-chart-3" @click="openKanban">
          看板视图
        </CompatButton>
        <CompatButton icon="i-lucide-chart-line" @click="openFunnel">
          漏斗报表
        </CompatButton>
      </div>
    </div>

    <UCard class="filter-bar">
      <CompatForm :inline="true" :model="filter">
        <CompatFormItem label="阶段">
          <CompatSelect
            v-model="filter.stage"
            placeholder="全部"
            clearable
            style="width: 220px"
          >
            <CompatOption
              v-for="m in STAGE_META"
              :key="m.value"
              :label="`${m.label} (${m.probability}%)`"
              :value="m.value"
            >
              <span>{{ m.label }}</span>
              <span style="float: right; color: var(--cs-muted)">
                {{ m.probability }}%
              </span>
            </CompatOption>
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="我的商机">
          <CompatSwitch v-model="filter.onlyMine" @change="onFilterChange" />
        </CompatFormItem>
        <CompatFormItem>
          <CompatButton type="primary" @click="onFilterChange">查询</CompatButton>
          <CompatButton @click="onResetFilter">重置</CompatButton>
        </CompatFormItem>
      </CompatForm>
    </UCard>

    <UCard>
      <CompatTable
        :data="opportunities"
        :loading="loading"
        empty-text="暂无商机数据"
        style="width: 100%"
      >
        <CompatTableColumn prop="title" label="商机标题" min-width="220">
          <template #default="{ row }">
            <CompatLink type="primary" underline="hover" @click="openEdit(row)">{{ row.title }}</CompatLink>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="客户" width="180">
          <template #default="{ row }">
            {{ row.customer?.name || row.customerId }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="阶段" width="140">
          <template #default="{ row }">
            <CompatTag :type="stageMeta(row.stage).tagType" effect="light">
              {{ stageLabel(row.stage) }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="商机金额" width="160" align="right">
          <template #default="{ row }">
            {{ formatCurrency(row.valueAmount) }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="转化率" width="100" align="center">
          <template #default="{ row }">
            {{ row.probability }}%
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="预期值" width="160" align="right">
          <template #default="{ row }">
            {{ formatCurrency(expectedValue(row)) }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="预期成交" width="120">
          <template #default="{ row }">
            {{ row.expectedCloseDate || '—' }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="业务员" width="120">
          <template #default="{ row }">
            {{ row.owner?.realName || row.owner?.username || row.ownerId }}
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <div class="inline-flex items-center gap-2 whitespace-nowrap">
              <CompatButton type="primary" link @click="openEdit(row)">编辑</CompatButton>
              <CompatButton type="primary" link @click="openTransition(row)">
                变更阶段
              </CompatButton>
              <CompatButton type="danger" link @click="confirmDelete(row)">删除</CompatButton>
            </div>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <div v-if="totalElements > 0" class="mt-5 flex justify-end">
        <CompatPagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="totalElements"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="fetchList"
          @size-change="fetchList"
        />
      </div>
    </UCard>

    <!-- Create / Edit dialog -->
    <CompatDialog
      v-model="dialogVisible"
      :title="dialogTitle"
      width="640px"
      @close="closeDialog"
    >
      <CompatForm
        ref="formRef"
        :model="form"
        :rules="formRules"
        label-width="120px"
      >
        <CompatFormItem label="客户" prop="customerId">
          <CompatSelect
            v-model="form.customerId"
            placeholder="选择客户"
            filterable
            :disabled="isEdit"
            class="w-full"
          >
            <CompatOption
              v-for="c in customers"
              :key="c.id"
              :label="c.name"
              :value="c.id"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="商机标题" prop="title">
          <CompatInput v-model="form.title" placeholder="例如: 长期合作年度采购协议" class="w-full" />
        </CompatFormItem>
        <CompatFormItem label="阶段" prop="stage" v-if="!isEdit">
          <CompatSelect v-model="form.stage" class="w-full">
            <CompatOption
              v-for="m in STAGE_META"
              :key="m.value"
              :label="`${m.label} (默认 ${m.probability}%)`"
              :value="m.value"
            />
          </CompatSelect>
          <div class="hint-text">
            阶段决定默认转化率, 创建后可通过"变更阶段"流转 (per state machine).
          </div>
        </CompatFormItem>
        <CompatFormItem label="商机金额" prop="valueAmount">
          <CompatInputNumber
            v-model="form.valueAmount"
            :precision="2"
            :step="1000"
            :min="0"
            class="w-full"
            placeholder="人民币 ¥"
          />
        </CompatFormItem>
        <CompatFormItem label="转化率" prop="probability">
          <CompatInputNumber
            v-model="form.probability"
            :min="0"
            :max="100"
            :step="5"
            style="width: 200px"
          />
          <span class="hint-text" style="margin-left: 12px">
            % (空表示使用阶段默认)
          </span>
        </CompatFormItem>
        <CompatFormItem label="预期成交日期" prop="expectedCloseDate">
          <CompatDatePicker
            v-model="form.expectedCloseDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="预期成交日"
            class="w-full"
          />
        </CompatFormItem>
        <CompatFormItem label="业务员" prop="ownerId">
          <CompatSelect
            v-model="form.ownerId"
            placeholder="选择业务员"
            filterable
            class="w-full"
          >
            <CompatOption
              v-for="u in salesUsers"
              :key="u.id"
              :label="u.realName || u.username"
              :value="u.id"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="描述">
          <CompatInput
            v-model="form.description"
            type="textarea"
            :rows="3"
            placeholder="商机背景 / 沟通要点 / 后续计划等"
            class="w-full"
          />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="closeDialog">取消</CompatButton>
        <CompatButton type="primary" :loading="submitting" @click="onSubmit">
          {{ isEdit ? '保存' : '创建' }}
        </CompatButton>
      </template>
    </CompatDialog>

    <!-- Transition stage dialog -->
    <CompatDialog
      v-model="transitionVisible"
      title="变更商机阶段"
      width="560px"
    >
      <div v-if="transitionTarget" class="transition-form">
        <div class="context-bar">
          <strong>{{ transitionTarget.title }}</strong>
          <div>
            当前阶段:
            <CompatTag :type="stageMeta(transitionTarget.stage).tagType" effect="light">
              {{ stageLabel(transitionTarget.stage) }}
            </CompatTag>
            <span class="hint-text" style="margin-left: 8px">
              当前转化率 {{ transitionTarget.probability }}%
            </span>
          </div>
        </div>
        <CompatForm :model="transitionForm" label-width="100px">
          <CompatFormItem label="目标阶段" required>
            <CompatSelect v-model="transitionForm.newStage" class="w-full">
              <CompatOption
                v-for="m in STAGE_META"
                :key="m.value"
                :label="`${m.label} (默认 ${m.probability}%)`"
                :value="m.value"
              />
            </CompatSelect>
          </CompatFormItem>
          <CompatFormItem v-if="reasonRequired" label="原因" required>
            <CompatSelect
              v-model="transitionForm.reasonPreset"
              placeholder="选择标准原因"
              class="mb-1.5 w-full"
            >
              <CompatOption
                v-for="r in reasonPresets"
                :key="r"
                :label="r"
                :value="r"
              />
              <CompatOption label="其他 (自定义)" value="OTHER" />
            </CompatSelect>
            <CompatInput
              v-if="transitionForm.reasonPreset === 'OTHER'"
              v-model="transitionForm.reason"
              type="textarea"
              :rows="2"
              placeholder="补充原因详情"
              class="w-full"
            />
          </CompatFormItem>
          <CompatFormItem v-if="isSkipForward" label="跳级确认">
            <CompatCheckbox v-model="transitionForm.confirmSkip">
              确认跨越多个阶段直接转换
            </CompatCheckbox>
            <div class="hint-text">
              你正从 {{ stageLabel(transitionTarget.stage) }} 直接跳到
              {{ stageLabel(transitionForm.newStage) }}, 请确认理解后续 funnel 数据将丢失中间状态.
            </div>
          </CompatFormItem>
          <CompatFormItem label="转化率覆盖">
            <CompatInputNumber
              v-model="transitionForm.probabilityOverride"
              :min="0"
              :max="100"
              :step="5"
              style="width: 200px"
            />
            <span class="hint-text" style="margin-left: 12px">
              空 = 使用目标阶段默认
            </span>
          </CompatFormItem>
        </CompatForm>
      </div>
      <template #footer>
        <CompatButton @click="transitionVisible = false">取消</CompatButton>
        <CompatButton
          type="primary"
          :loading="transitioning"
          @click="onSubmitTransition"
        >
          确认变更
        </CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import {
  CompatButton,
  CompatCheckbox,
  CompatDatePicker,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatLink,
  CompatOption,
  CompatPagination,
  CompatSelect,
  CompatSwitch,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import type { CompatFormInstance, CompatFormRules } from '@/components/compat';
import { useToast } from '@nuxt/ui/composables/useToast';
import { useOverlay } from '@nuxt/ui/composables/useOverlay';
import CompatMessageDialog from '@/components/compat/CompatMessageDialog.vue';
import type { BoxMode, BoxOptions, BoxResult } from '@/components/compat/messageContracts';
import '@/components/compat/messages.css';
import {
  STAGE_META,
  type OpportunityStage,
  type SalesOpportunity,
  stageMeta,
  stageLabel,
  formatCurrency,
  expectedValue,
  listOpportunities,
  createOpportunity,
  updateOpportunity,
  transitionStage,
  deleteOpportunity,
} from '@/api/salesOpportunity';
import { get } from '@/api/request';
import { useAuthStore } from '@/store/modules/auth';

const router = useRouter();
const authStore = useAuthStore();
const toast = useToast();
const overlay = useOverlay();

function notify(description: string, color: 'success' | 'error' | 'warning' | 'info' = 'info') {
  toast.add({
    description,
    color,
    duration: color === 'error' ? Infinity : 3000,
    progress: color !== 'error',
    close: color === 'error',
    class: ['compat-message-toast'],
  });
}

async function openMessageBox(mode: BoxMode, message: string, title: string, options: BoxOptions = {}): Promise<BoxResult> {
  const instance = overlay.create(CompatMessageDialog, {
    destroyOnClose: true,
    props: { mode, title, message, options },
  });
  const result = await instance.open() as BoxResult;
  if (result.action !== 'confirm') {
    throw result.action === 'close' && !options.distinguishCancelAndClose ? 'cancel' : result.action;
  }
  return result;
}
const factoryId = computed(() => authStore.factoryId || '');
const currentUserId = computed<number>(() => Number((authStore.user as { id?: number } | null)?.id || 0));

// ==================== State ====================
const opportunities = ref<SalesOpportunity[]>([]);
const totalElements = ref(0);
const loading = ref(false);
const page = ref(1);
const size = ref(20);
const filter = reactive<{ stage?: OpportunityStage; onlyMine: boolean }>({
  stage: undefined,
  onlyMine: false,
});

const customers = ref<Array<{ id: string; name: string }>>([]);
const salesUsers = ref<Array<{ id: number; username?: string; realName?: string }>>([]);

// ==================== Create/Edit Dialog ====================
const dialogVisible = ref(false);
const isEdit = ref(false);
const editingId = ref<string | null>(null);
const submitting = ref(false);
const formRef = ref<CompatFormInstance>();
const form = reactive<{
  customerId: string;
  title: string;
  stage: OpportunityStage;
  valueAmount?: number | null;
  probability?: number | null;
  expectedCloseDate?: string | null;
  ownerId: number;
  description?: string;
}>({
  customerId: '',
  title: '',
  stage: 'LEAD',
  valueAmount: null,
  probability: null,
  expectedCloseDate: null,
  ownerId: 0,
  description: '',
});

const formRules: CompatFormRules = {
  customerId: [{ required: true, message: '请选择客户', trigger: 'change' }],
  title: [{ required: true, message: '请输入商机标题', trigger: 'blur' }],
  ownerId: [{ required: true, message: '请选择业务员', trigger: 'change' }],
};

const dialogTitle = computed(() => (isEdit.value ? '编辑商机' : '新增商机'));

// ==================== Transition dialog ====================
const transitionVisible = ref(false);
const transitionTarget = ref<SalesOpportunity | null>(null);
const transitioning = ref(false);
const transitionForm = reactive<{
  newStage: OpportunityStage;
  reasonPreset: string;
  reason: string;
  confirmSkip: boolean;
  probabilityOverride?: number | null;
}>({
  newStage: 'QUALIFIED',
  reasonPreset: '',
  reason: '',
  confirmSkip: false,
  probabilityOverride: null,
});

// 防呆 R3: 标准 reason 选项
const reasonPresets = [
  '客户预算未确认',
  '客户需要技术评估',
  '商务谈判中',
  '客户主动推进',
  '客户暂缓',
  '内部审批通过',
];

const isSkipForward = computed(() => {
  if (!transitionTarget.value) return false;
  const fromMeta = stageMeta(transitionTarget.value.stage);
  const toMeta = stageMeta(transitionForm.newStage);
  return !fromMeta.terminal && !toMeta.terminal && toMeta.order - fromMeta.order > 1;
});

const isBackward = computed(() => {
  if (!transitionTarget.value) return false;
  const fromMeta = stageMeta(transitionTarget.value.stage);
  const toMeta = stageMeta(transitionForm.newStage);
  return !fromMeta.terminal && !toMeta.terminal && toMeta.order < fromMeta.order;
});

const isReactivate = computed(() => {
  if (!transitionTarget.value) return false;
  const fromMeta = stageMeta(transitionTarget.value.stage);
  const toMeta = stageMeta(transitionForm.newStage);
  return fromMeta.terminal && !toMeta.terminal;
});

const reasonRequired = computed(
  () => isSkipForward.value || isBackward.value || isReactivate.value,
);

// ==================== API ====================
async function fetchList() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await listOpportunities(factoryId.value, {
      stage: filter.stage,
      ownerId: filter.onlyMine ? currentUserId.value : undefined,
      page: page.value - 1,
      size: size.value,
    });
    opportunities.value = res.content || [];
    totalElements.value = res.totalElements || 0;
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : '加载商机列表失败';
    notify(msg, 'error');
  } finally {
    loading.value = false;
  }
}

async function fetchDependencies() {
  if (!factoryId.value) return;
  try {
    const [custRes, userRes] = await Promise.all([
      get<{ content: Array<{ id: string; name: string }> }>(
        `/${factoryId.value}/customers`,
        { params: { page: 1, size: 200 } },
      ),
      // UserController.getUserList uses the shared `PageRequest` DTO (@Min(1) on `page`,
      // 1-based — offset = (page-1)*size), unlike SalesOpportunityController's raw
      // Spring Pageable (0-based). Sending page:0 here violated @Min(1) and surfaced as
      // "页码必须大于0" (INVALID_PAGE) whenever this dropdown-dependency fetch ran.
      // 🔴 2026-08-22: 改调只读名录 —— 这里只要「谁是谁」填负责人下拉,
      //   不该为此要求 hr 权限。⚠️ 返回的是**数组**, 不再有分页壳。
      get<Array<{ id: number; username?: string; realName?: string; fullName?: string }>>(
        `/${factoryId.value}/users/directory`,
      ),
    ]);
    if (custRes.success && custRes.data) {
      customers.value = custRes.data.content || [];
    }
    if (userRes.success && userRes.data) {
      salesUsers.value = (Array.isArray(userRes.data) ? userRes.data : []).map((u) => ({
        id: u.id,
        username: u.username,
        realName: u.fullName || u.realName,
      }));
    }
  } catch (e) {
    // 防呆 R5 — UI 不阻塞列表查看, 仅创建时报错
    console.warn('加载客户/用户列表失败, 创建商机将不可选 dropdown', e);
  }
}

// ==================== Handlers ====================
function onFilterChange() {
  page.value = 1;
  fetchList();
}

function onResetFilter() {
  filter.stage = undefined;
  filter.onlyMine = false;
  page.value = 1;
  fetchList();
}

function openCreate() {
  isEdit.value = false;
  editingId.value = null;
  Object.assign(form, {
    customerId: '',
    title: '',
    stage: 'LEAD' as OpportunityStage,
    valueAmount: null,
    probability: null,
    expectedCloseDate: null,
    ownerId: currentUserId.value || 0,
    description: '',
  });
  dialogVisible.value = true;
}

function openEdit(opp: SalesOpportunity) {
  isEdit.value = true;
  editingId.value = opp.id;
  Object.assign(form, {
    customerId: opp.customerId,
    title: opp.title,
    stage: opp.stage,
    valueAmount: opp.valueAmount ?? null,
    probability: opp.probability ?? null,
    expectedCloseDate: opp.expectedCloseDate ?? null,
    ownerId: opp.ownerId,
    description: opp.description ?? '',
  });
  dialogVisible.value = true;
}

function closeDialog() {
  dialogVisible.value = false;
  formRef.value?.resetFields();
}

async function onSubmit() {
  if (!formRef.value) return;
  await formRef.value.validate(async (valid) => {
    if (!valid) return;
    submitting.value = true;
    try {
      if (isEdit.value && editingId.value) {
        await updateOpportunity(factoryId.value, editingId.value, {
          title: form.title,
          valueAmount: form.valueAmount ?? null,
          probability: form.probability ?? null,
          expectedCloseDate: form.expectedCloseDate ?? null,
          ownerId: form.ownerId,
          description: form.description,
        });
        notify('商机已更新', 'success');
      } else {
        await createOpportunity(factoryId.value, {
          customerId: form.customerId,
          title: form.title,
          stage: form.stage,
          valueAmount: form.valueAmount ?? null,
          probability: form.probability ?? null,
          expectedCloseDate: form.expectedCloseDate ?? null,
          ownerId: form.ownerId,
          description: form.description,
          createdBy: currentUserId.value,
        });
        notify('商机已创建', 'success');
      }
      closeDialog();
      fetchList();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : '操作失败';
      notify(msg, 'error');
    } finally {
      submitting.value = false;
    }
  });
}

function openTransition(opp: SalesOpportunity) {
  transitionTarget.value = opp;
  // Default: next stage if non-terminal, else CLOSED_LOST
  const fromMeta = stageMeta(opp.stage);
  let suggest: OpportunityStage = opp.stage;
  if (!fromMeta.terminal) {
    const next = STAGE_META.find((m) => m.order === fromMeta.order + 1);
    if (next) suggest = next.value;
  }
  Object.assign(transitionForm, {
    newStage: suggest,
    reasonPreset: '',
    reason: '',
    confirmSkip: false,
    probabilityOverride: null,
  });
  transitionVisible.value = true;
}

async function onSubmitTransition() {
  if (!transitionTarget.value) return;
  if (reasonRequired.value && !transitionForm.reasonPreset) {
    notify('请选择变更原因', 'warning');
    return;
  }
  if (transitionForm.reasonPreset === 'OTHER' && !transitionForm.reason.trim()) {
    notify('请填写原因详情', 'warning');
    return;
  }

  const finalReason =
    transitionForm.reasonPreset === 'OTHER'
      ? transitionForm.reason.trim()
      : transitionForm.reasonPreset;

  transitioning.value = true;
  try {
    await transitionStage(factoryId.value, transitionTarget.value.id, {
      newStage: transitionForm.newStage,
      reason: finalReason || undefined,
      confirmSkip: transitionForm.confirmSkip,
      probabilityOverride: transitionForm.probabilityOverride ?? undefined,
      changedBy: currentUserId.value,
    });
    notify('商机阶段已变更', 'success');
    transitionVisible.value = false;
    fetchList();
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : '阶段变更失败';
    notify(msg, 'error');
  } finally {
    transitioning.value = false;
  }
}

async function confirmDelete(opp: SalesOpportunity) {
  try {
    await openMessageBox('confirm', '确定删除此商机吗?', opp.title, { type: 'warning' });
    await onDelete(opp);
  } catch { /* cancelled */ }
}

async function onDelete(opp: SalesOpportunity) {
  try {
    await deleteOpportunity(factoryId.value, opp.id);
    notify('商机已删除', 'success');
    fetchList();
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : '删除失败';
    notify(msg, 'error');
  }
}

function openKanban() {
  router.push({ name: 'CrmOpportunityKanban' }).catch(() => {
    void openMessageBox(
      'alert',
      '看板视图路由暂不可达, 请检查路由配置.',
      '看板视图',
      { type: 'info' },
    );
  });
}

function openFunnel() {
  router.push({ name: 'CrmOpportunityFunnel' }).catch(() => {
    void openMessageBox(
      'alert',
      '漏斗报表路由暂不可达, 请检查路由配置.',
      '漏斗报表',
      { type: 'info' },
    );
  });
}

// ==================== Lifecycle ====================
onMounted(async () => {
  await fetchDependencies();
  fetchList();
});

watch(() => filter.onlyMine, () => {
  onFilterChange();
});
</script>

<style scoped>
.sales-opportunity-list {
  padding: 16px;
}
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.page-header h2 {
  margin: 0;
  font-size: 20px;
}
.header-actions {
  display: flex;
  gap: 8px;
}
.filter-bar {
  margin-bottom: 16px;
}
.hint-text {
  color: var(--cs-muted);
  font-size: 12px;
}
.context-bar {
  padding: 12px;
  background: var(--cs-surface-subtle);
  border-radius: 4px;
  margin-bottom: 16px;
}
.transition-form {
  padding: 8px 0;
}
</style>
