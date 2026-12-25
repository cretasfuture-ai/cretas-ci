<script setup lang="ts">
// Sprint 7 wave 2 T5 — 提成规则 admin CRUD.
// HJ Round 13 §15 业绩 6 项: 提成规则配置 (sales/customerType nullable for most-specific match).
// 防呆 R1: percentage 0-100 (input :max).
import { ref, computed, onMounted } from 'vue';
import {
  CompatButton,
  CompatDatePicker,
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
import { useSalesFeedback } from '@/views/sales/salesFeedback';
import { handleCatchError } from '@/utils/errorToast';
import {
  listRules,
  createRule,
  updateRule,
  deleteRule,
  type CommissionRule,
} from '@/api/salesTarget';
import { useAuthStore } from '@/store/modules/auth';
import { toDateString } from '@/utils/dateFormat';

const { notify, confirmBox } = useSalesFeedback();

const auth = useAuthStore();
const currentUserId = computed<number | null>(() =>
  auth.user && typeof auth.user.id === 'number' ? auth.user.id : null,
);

const rules = ref<CommissionRule[]>([]);
const loading = ref(false);

const dialogOpen = ref(false);
const editingId = ref<string | null>(null);
const form = ref({
  salesId: null as number | null,
  customerType: '' as string,
  percentage: 5,
  effectiveFrom: toDateString(new Date()),
  effectiveTo: '' as string,
  active: true,
});

async function load(): Promise<void> {
  loading.value = true;
  try {
    rules.value = await listRules();
  } catch (e) {
    handleCatchError(e, '加载规则失败');
  } finally {
    loading.value = false;
  }
}

function openCreate(): void {
  editingId.value = null;
  form.value = {
    salesId: null,
    customerType: '',
    percentage: 5,
    effectiveFrom: toDateString(new Date()),
    effectiveTo: '',
    active: true,
  };
  dialogOpen.value = true;
}

function openEdit(row: CommissionRule): void {
  editingId.value = row.id;
  form.value = {
    salesId: row.salesId,
    customerType: row.customerType || '',
    percentage: Number(row.percentage),
    effectiveFrom: row.effectiveFrom,
    effectiveTo: row.effectiveTo || '',
    active: row.active,
  };
  dialogOpen.value = true;
}

async function onSubmit(): Promise<void> {
  if (currentUserId.value === null) {
    notify.warning('未取得当前用户身份');
    return;
  }
  if (form.value.percentage == null || form.value.percentage < 0 || form.value.percentage > 100) {
    notify.warning('百分比必须 0-100');
    return;
  }
  if (!form.value.effectiveFrom) {
    notify.warning('请选择生效日');
    return;
  }
  try {
    if (editingId.value) {
      await updateRule(editingId.value, {
        percentage: form.value.percentage,
        effectiveFrom: form.value.effectiveFrom,
        effectiveTo: form.value.effectiveTo || null,
        active: form.value.active,
      });
      notify.success('规则已更新');
    } else {
      await createRule({
        salesId: form.value.salesId,
        customerType: form.value.customerType || null,
        percentage: form.value.percentage,
        effectiveFrom: form.value.effectiveFrom,
        effectiveTo: form.value.effectiveTo || null,
        createdBy: currentUserId.value,
      });
      notify.success('规则已创建');
    }
    dialogOpen.value = false;
    await load();
  } catch (e) {
    handleCatchError(e, '保存失败');
  }
}

async function onDelete(row: CommissionRule): Promise<void> {
  try {
    await confirmBox(
      `确认删除规则 (销售员=${row.salesId ?? '所有'} / 客户类型=${row.customerType ?? '所有'} / ${row.percentage}%)?`,
      '删除规则',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    );
    await deleteRule(row.id);
    notify.success('已删除');
    await load();
  } catch (e) {
    if (e === 'cancel' || (e instanceof Error && e.message === 'cancel')) return;
    handleCatchError(e, '删除失败');
  }
}

onMounted(load);
</script>

<template>
  <div class="commission-rule-config">
    <div class="header">
      <h2>提成规则配置 (admin)</h2>
      <p class="subtitle">
        most-specific wins: 销售员+客户类型 &gt; 销售员 &gt; 客户类型 &gt; 通用 — HJ Round 13 §15 业绩 6 项
      </p>
      <div class="action-bar">
        <CompatButton type="primary" @click="openCreate">+ 新建规则</CompatButton>
      </div>
    </div>

    <CompatTable :loading="loading" :data="rules" border>
      <CompatTableColumn label="销售员 ID" width="120">
        <template #default="{ row }">{{ row.salesId ?? '所有' }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="客户类型" width="120">
        <template #default="{ row }">{{ row.customerType ?? '所有' }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="百分比" width="100">
        <template #default="{ row }">{{ row.percentage }}%</template>
      </CompatTableColumn>
      <CompatTableColumn prop="effectiveFrom" label="生效日" width="140" />
      <CompatTableColumn label="结束日" width="140">
        <template #default="{ row }">{{ row.effectiveTo ?? '永久' }}</template>
      </CompatTableColumn>
      <CompatTableColumn label="启用" width="80">
        <template #default="{ row }">
          <CompatTag :type="row.active ? 'success' : 'info'">{{ row.active ? '启用' : '关闭' }}</CompatTag>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="操作" width="200" fixed="right">
        <template #default="{ row }">
          <CompatButton size="small" @click="openEdit(row)">编辑</CompatButton>
          <CompatButton size="small" type="danger" @click="onDelete(row)">删除</CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>

    <CompatDialog
      v-model="dialogOpen"
      :title="editingId ? '编辑提成规则' : '新建提成规则'"
      width="500px"
    >
      <CompatForm label-width="120px">
        <CompatFormItem label="销售员 ID">
          <CompatInputNumber v-model="form.salesId" :min="0" controls-position="right" />
          <span style="color: #999; font-size: 12px; margin-left: 8px">留空 = 适用所有销售员</span>
        </CompatFormItem>
        <CompatFormItem label="客户类型">
          <CompatInput v-model="form.customerType" placeholder="留空 = 适用所有客户类型" />
        </CompatFormItem>
        <CompatFormItem label="百分比" required>
          <CompatInputNumber
            v-model="form.percentage"
            :min="0"
            :max="100"
            :step="0.5"
            :precision="2"
            controls-position="right"
          />
          <span style="color: #999; font-size: 12px; margin-left: 8px">0-100, R1 防呆</span>
        </CompatFormItem>
        <CompatFormItem label="生效日" required>
          <CompatDatePicker v-model="form.effectiveFrom" type="date" value-format="YYYY-MM-DD" />
        </CompatFormItem>
        <CompatFormItem label="结束日">
          <CompatDatePicker v-model="form.effectiveTo" type="date" value-format="YYYY-MM-DD" placeholder="留空 = 永久" />
        </CompatFormItem>
        <CompatFormItem label="启用">
          <CompatSwitch v-model="form.active" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogOpen = false">取消</CompatButton>
        <CompatButton type="primary" @click="onSubmit">保存</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<style lang="scss" scoped>
.commission-rule-config {
  padding: 16px;
  .header { margin-bottom: 16px;
    h2 { margin: 0; }
    .subtitle { color: var(--cs-muted); margin: 4px 0 12px; font-size: 13px; }
    .action-bar { margin-top: 8px; }
  }
}
</style>
