<!--
  Sprint 4 W1 S-CUSTOMER-TAB-1: tab 1 跟踪记录 (CRUD).
  防呆 R2: 新增/编辑 dialog header 含 客户名 + 编号.
  Backend: /api/mobile/{factoryId}/sales/customer-tracking?customerId= (Phase A A6, R4 dedup on POST).
  4 位一体 error: 409 (R4 dedup) confirmBox jump; other errors sticky toast with backend message.
-->
<template>
  <div class="tracking-tab">
    <div class="toolbar">
      <span class="title">跟踪记录</span>
      <div class="actions">
        <CompatButton icon="i-lucide-refresh-cw" @click="fetchList" :loading="state === 'loading'">刷新</CompatButton>
        <CompatButton type="primary" icon="i-lucide-plus" @click="openCreateDialog">新增跟踪</CompatButton>
      </div>
    </div>

    <CompatSkeleton v-if="state === 'loading'" :rows="5" animated />

    <CompatEmpty v-else-if="state === 'empty'" description="暂无跟踪记录" :image-size="80">
      <CompatButton type="primary" @click="openCreateDialog">立即新增第一条</CompatButton>
    </CompatEmpty>

    <div v-else-if="state === 'error'" class="error-panel">
      <CompatResult icon="error" :title="errorMsg">
        <template #extra>
          <CompatButton type="primary" @click="fetchList">重试</CompatButton>
        </template>
      </CompatResult>
    </div>

    <template v-else>
      <CompatTable :data="records" border stripe size="small">
        <CompatTableColumn label="时间" prop="recordTime" width="170">
          <template #default="{ row }">{{ formatDate(row.recordTime) }}</template>
        </CompatTableColumn>
        <CompatTableColumn label="类型" prop="trackingType" width="100">
          <template #default="{ row }">
            <CompatTag v-if="row.trackingType" size="small" :type="typeTagType(row.trackingType)">
              {{ trackingTypeLabel(row.trackingType) }}
            </CompatTag>
            <span v-else>—</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="跟踪人" prop="recorderName" width="120" />
        <CompatTableColumn label="内容" prop="content" min-width="240" show-overflow-tooltip />
        <CompatTableColumn label="联系人" prop="contactPerson" width="100" />
        <CompatTableColumn label="电话" prop="contactPhone" width="130" />
        <CompatTableColumn label="备注" prop="remark" min-width="160" show-overflow-tooltip />
        <CompatTableColumn label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <CompatButton link type="primary" @click="openEditDialog(row)">编辑</CompatButton>
            <CompatButton link type="danger" @click="confirmDelete(row)">删除</CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <CompatPagination
        class="pagination"
        background
        layout="prev, pager, next, total"
        :total="totalElements"
        :page-size="pageSize"
        :current-page="currentPage"
        @current-change="onPageChange"
      />
    </template>

    <!-- R2: dialog header 含 客户名 + 编号 -->
    <CompatDialog
      v-model="dialogVisible"
      :title="dialogTitle"
      width="600px"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <CompatForm ref="formRef" :model="form" :rules="rules" label-width="90px">
        <!-- 防呆 R3 dropdown — 6 options enforced, no free text -->
        <CompatFormItem label="跟踪类型" prop="trackingType">
          <CompatSelect v-model="form.trackingType" placeholder="请选择跟踪类型" style="width: 100%">
            <CompatOption
              v-for="t in TRACKING_TYPES"
              :key="t.value"
              :value="t.value"
              :label="t.label"
            />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="跟踪内容" prop="content">
          <CompatInput v-model="form.content" type="textarea" :rows="4" placeholder="请输入跟踪记录内容" />
        </CompatFormItem>
        <CompatFormItem label="联系人" prop="contactPerson">
          <CompatInput v-model="form.contactPerson" placeholder="对方联系人" />
        </CompatFormItem>
        <CompatFormItem label="电话" prop="contactPhone">
          <CompatInput v-model="form.contactPhone" placeholder="联系电话" />
        </CompatFormItem>
        <CompatFormItem label="地址" prop="address">
          <CompatInput v-model="form.address" placeholder="拜访/沟通地址" />
        </CompatFormItem>
        <CompatFormItem label="备注" prop="remark">
          <CompatInput v-model="form.remark" type="textarea" :rows="2" placeholder="可选" />
        </CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" :loading="submitLoading" @click="submitForm">
          {{ editingId ? '保存修改' : '提交' }}
        </CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useSalesFeedback } from '@/views/sales/salesFeedback';
import {
  CompatButton,
  CompatDialog,
  CompatEmpty,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatPagination,
  CompatResult,
  CompatSelect,
  CompatSkeleton,
  CompatTable,
  CompatTableColumn,
  CompatTag,
  type CompatFormInstance,
  type CompatFormRules,
} from '@/components/compat';
import { useAuthStore } from '@/store/modules/auth';
import { storeToRefs } from 'pinia';
import {
  listTrackingRecords,
  createTrackingRecord,
  updateTrackingRecord,
  deleteTrackingRecord,
  TRACKING_TYPES,
  trackingTypeLabel,
  type CustomerTrackingRecord,
  type CreateTrackingRecordRequest,
  type UpdateTrackingRecordRequest,
  type TrackingType,
} from '@/api/customerTracking';
import type { Customer } from '@/api/customer';

const props = defineProps<{
  customerId: string;
  customer: Customer | null;
}>();

const { notify, confirmBox } = useSalesFeedback();
const router = useRouter();
const authStore = useAuthStore();
const { factoryId } = storeToRefs(authStore);

const state = ref<'loading' | 'ready' | 'empty' | 'error'>('loading');
const errorMsg = ref('');
const records = ref<CustomerTrackingRecord[]>([]);
const totalElements = ref(0);
const currentPage = ref(1);
const pageSize = 20;

const dialogVisible = ref(false);
const editingId = ref<number | null>(null);
const submitLoading = ref(false);
const formRef = ref<CompatFormInstance | null>(null);
const form = ref<CreateTrackingRecordRequest>({
  customerId: props.customerId,
  content: '',
  contactPerson: '',
  contactPhone: '',
  address: '',
  remark: '',
  trackingType: 'PHONE',
});

const rules: CompatFormRules = {
  content: [{ required: true, message: '请输入跟踪内容', trigger: 'blur' }],
  trackingType: [{ required: true, message: '请选择跟踪类型', trigger: 'change' }],
};

const dialogTitle = computed(() => {
  const action = editingId.value ? '编辑跟踪' : '新增跟踪';
  const name = props.customer?.name || '';
  const code = props.customer?.customerCode || '';
  // 防呆 R2: header 含 客户名 + 编号
  return name && code ? `${action} — ${name} (${code})` : action;
});

function formatDate(s?: string): string {
  if (!s) return '—';
  return new Date(s).toLocaleString('zh-CN', { hour12: false });
}

function typeTagType(t?: string): 'success' | 'warning' | 'info' | 'primary' | 'danger' {
  switch (t) {
    case 'PHONE': return 'primary';
    case 'WECHAT': return 'success';
    case 'EMAIL': return 'info';
    case 'VISIT': return 'warning';
    case 'VIDEO': return 'primary';
    default: return 'info';
  }
}

async function fetchList() {
  if (!factoryId.value) return;
  state.value = 'loading';
  try {
    const page = await listTrackingRecords(factoryId.value, {
      customerId: props.customerId,
      page: currentPage.value - 1,
      size: pageSize,
    });
    records.value = page.content;
    totalElements.value = page.totalElements;
    state.value = records.value.length === 0 ? 'empty' : 'ready';
  } catch (e: any) {
    handleError(e);
  }
}

function handleError(e: any) {
  const status = e?.response?.status || e?.code;
  const backendMsg = e?.response?.data?.message || e?.message;
  if (status === 403) {
    state.value = 'error';
    errorMsg.value = '无权查看此客户的跟踪记录';
  } else {
    state.value = 'error';
    errorMsg.value = backendMsg || '加载失败';
    // 4 位一体: sticky + 后端 message 原文 + showClose
    notify.error({ message: errorMsg.value, duration: 0, showClose: true });
  }
  console.error('[CustomerDetail/TrackingTab] fetch failed:', e);
}

function onPageChange(p: number) {
  currentPage.value = p;
  fetchList();
}

function openCreateDialog() {
  editingId.value = null;
  form.value = {
    customerId: props.customerId,
    content: '',
    contactPerson: '',
    contactPhone: '',
    address: '',
    remark: '',
    trackingType: 'PHONE',
  };
  dialogVisible.value = true;
}

function openEditDialog(row: CustomerTrackingRecord) {
  editingId.value = row.id;
  form.value = {
    customerId: row.customerId,
    content: row.content,
    contactPerson: row.contactPerson || '',
    contactPhone: row.contactPhone || '',
    address: row.address || '',
    remark: row.remark || '',
    trackingType: row.trackingType || 'PHONE',
  };
  dialogVisible.value = true;
}

async function submitForm() {
  if (!formRef.value || !factoryId.value) return;
  await formRef.value.validate(async (valid) => {
    if (!valid) return;
    submitLoading.value = true;
    try {
      if (editingId.value) {
        const body: UpdateTrackingRecordRequest = {
          content: form.value.content,
          contactPerson: form.value.contactPerson,
          contactPhone: form.value.contactPhone,
          address: form.value.address,
          remark: form.value.remark,
        };
        await updateTrackingRecord(factoryId.value, editingId.value, body);
        notify.success('已更新');
      } else {
        await createTrackingRecord(factoryId.value, form.value);
        notify.success('跟踪记录已创建');
      }
      dialogVisible.value = false;
      await fetchList();
    } catch (e: any) {
      // 防呆 R4 dedup: 后端 409 with actionHint URL → confirm + navigate
      const status = e?.response?.status || e?.code;
      const backendMsg = e?.response?.data?.message || e?.message || '操作失败';
      const actionHint = e?.response?.data?.actionHint;
      if (status === 409 && actionHint) {
        try {
          await confirmBox(
            `${backendMsg} 是否查看?`,
            '操作冲突',
            { type: 'warning', confirmButtonText: '查看', cancelButtonText: '取消' },
          );
          router.push(actionHint);
        } catch {
          // user cancelled
        }
      } else {
        notify.error({
          message: backendMsg,
          duration: 0,
          showClose: true,
        });
      }
      console.error('[CustomerDetail/TrackingTab] submit failed:', e);
    } finally {
      submitLoading.value = false;
    }
  });
}

async function confirmDelete(row: CustomerTrackingRecord) {
  // 防呆 R2: confirm 含 客户名 + 内容片段
  const preview = (row.content || '').substring(0, 30);
  try {
    await confirmBox(
      `确定删除「${props.customer?.name || '客户'}」的跟踪记录?\n\n内容: ${preview}${row.content.length > 30 ? '...' : ''}`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    );
  } catch {
    return;
  }
  if (!factoryId.value) return;
  try {
    await deleteTrackingRecord(factoryId.value, row.id);
    notify.success('已删除');
    await fetchList();
  } catch (e: any) {
    const backendMsg = e?.response?.data?.message || e?.message || '删除失败';
    notify.error({ message: backendMsg, duration: 0, showClose: true });
  }
}

onMounted(fetchList);
</script>

<style scoped>
.tracking-tab {
  padding: 8px 0;
}
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.toolbar .title {
  font-size: 14px;
  color: var(--el-text-color-secondary);
}
.pagination {
  margin-top: 16px;
  justify-content: flex-end;
  display: flex;
}
.error-panel {
  padding: 24px 0;
}
</style>
