<template>
  <UCard style="margin-top: 16px">
    <template #header>
      <div class="header">
        <strong>用户操作时间线</strong>
        <CompatButton @click="load(true)" :loading="loading">查询</CompatButton>
      </div>
    </template>
    <CompatForm inline @submit.prevent="load(true)">
      <CompatFormItem label="用户 ID"><CompatInput v-model="userId" placeholder="全部" clearable style="width: 120px" /></CompatFormItem>
      <CompatFormItem label="来源">
        <CompatSelect v-model="source" placeholder="全部" clearable style="width: 120px">
          <CompatOption label="页面" value="screen" /><CompatOption label="点击" value="click" />
          <CompatOption label="输入" value="input" /><CompatOption label="拦截" value="block" />
          <CompatOption label="接口" value="api" />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem label="关联 ID"><CompatInput v-model="correlationId" placeholder="可选" clearable style="width: 250px" /></CompatFormItem>
      <CompatFormItem label="时间"><CompatDatePicker v-model="range" type="datetimerange" value-format="YYYY-MM-DDTHH:mm:ss" range-separator="至" start-placeholder="开始" end-placeholder="结束" /></CompatFormItem>
    </CompatForm>
    <CompatTable :data="rows" :loading="loading" size="small" border>
      <CompatTableColumn label="发生时间" width="190">
        <template #default="{ row }">{{ new Date(row.occurred_at).toLocaleString() }}</template>
      </CompatTableColumn>
      <CompatTableColumn prop="user_id" label="用户 ID" width="95" />
      <CompatTableColumn prop="client" label="终端" width="105" />
      <CompatTableColumn prop="source" label="来源" width="85" />
      <CompatTableColumn prop="action" label="动作" min-width="140" />
      <CompatTableColumn prop="route" label="页面或接口" min-width="230" show-overflow-tooltip />
      <CompatTableColumn label="细节" min-width="260">
        <template #default="{ row }"><code>{{ describe(row.detail) }}</code></template>
      </CompatTableColumn>
      <CompatTableColumn prop="client_action_id" label="操作 ID" min-width="180" show-overflow-tooltip />
      <CompatTableColumn prop="correlation_id" label="请求 ID" min-width="180" show-overflow-tooltip />
    </CompatTable>
    <div class="footer">
      <span>本页 {{ rows.length }} 条。客户端动作是操作上报；接口行是服务端观察到的状态，细节含 asyncStarted=true 时只代表异步连接已启动。业务变更请结合上方操作日志核对。</span>
      <CompatButton :disabled="offset === 0" @click="offset -= 100; load(false)">上一页</CompatButton>
      <CompatButton :disabled="rows.length < 100" @click="offset += 100; load(false)">下一页</CompatButton>
    </div>
  </UCard>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import {
  CompatButton,
  CompatDatePicker,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import { get } from '@/api/request';
import { useAuthStore } from '@/store/modules/auth';

type Row = { id: number; user_id: number; client: string; source: string; action: string;
  route: string; detail: string; client_action_id: string | null; correlation_id: string | null;
  occurred_at: string };
const factoryId = computed(() => useAuthStore().factoryId);
const { notify } = useSystemFeedback();
const userId = ref('');
const source = ref('');
const correlationId = ref('');
const range = ref<[string, string] | null>(null);
const rows = ref<Row[]>([]);
const loading = ref(false);
let offset = 0;

function describe(raw: string): string {
  try { return JSON.stringify(JSON.parse(raw)); } catch { return raw || '{}'; }
}

async function load(reset: boolean): Promise<void> {
  if (reset) offset = 0;
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const params: Record<string, string | number> = { limit: 100, offset };
    if (userId.value.trim()) {
      if (!/^\d+$/.test(userId.value.trim())) { notify.warning('用户 ID 必须是数字'); return; }
      params.userId = userId.value.trim();
    }
    if (source.value) params.source = source.value;
    if (correlationId.value.trim()) params.correlationId = correlationId.value.trim();
    if (range.value) {
      params.start = new Date(range.value[0]).toISOString();
      params.end = new Date(range.value[1]).toISOString();
    }
    const response = await get<Row[]>(`/${factoryId.value}/activity-events`, { params });
    rows.value = response.data || [];
  } catch {
    notify.error('加载用户操作时间线失败');
  } finally {
    loading.value = false;
  }
}

onMounted((): void => { void load(true); });
</script>

<style scoped>
.header, .footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.footer { margin-top: 12px; color: var(--cs-muted); font-size: 12px; }
code { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
