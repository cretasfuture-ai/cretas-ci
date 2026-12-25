<template>
  <div class="llm-usage-page">
    <div class="page-header">
      <h2>LLM 用量监控</h2>
      <div class="controls">
        <CompatSelect v-model="days" @change="loadAll" style="width: 140px">
          <CompatOption :value="1" label="今日" />
          <CompatOption :value="7" label="近 7 天" />
          <CompatOption :value="30" label="近 30 天" />
          <CompatOption :value="90" label="近 90 天" />
        </CompatSelect>
        <CompatButton icon="i-lucide-refresh-cw" @click="loadAll" :loading="loading">刷新</CompatButton>
      </div>
    </div>

    <!-- Summary cards -->
    <CompatRow :gutter="16" class="summary-row">
      <CompatCol :span="6">
        <UCard class="summary-card">
          <div class="stat-title">调用次数</div>
          <div class="stat-value">{{ fmt(summary?.window?.calls) }}</div>
          <div class="stat-sub">今日 {{ fmt(summary?.today?.calls) }}</div>
        </UCard>
      </CompatCol>
      <CompatCol :span="6">
        <UCard class="summary-card">
          <div class="stat-title">Token 总量</div>
          <div class="stat-value">{{ fmtK(summary?.window?.total_tok) }}</div>
          <div class="stat-sub">今日 {{ fmtK(summary?.today?.total_tok) }}</div>
        </UCard>
      </CompatCol>
      <CompatCol :span="6">
        <UCard class="summary-card">
          <div class="stat-title">平均延时</div>
          <div class="stat-value">{{ fmt(summary?.window?.avg_ms) }} ms</div>
          <div class="stat-sub">输入 {{ fmtK(summary?.window?.input_tok) }} / 输出 {{ fmtK(summary?.window?.output_tok) }}</div>
        </UCard>
      </CompatCol>
      <CompatCol :span="6">
        <UCard class="summary-card" :class="{ 'error-card': (summary?.window?.errors || 0) > 0 }">
          <div class="stat-title">错误次数</div>
          <div class="stat-value" :style="{ color: (summary?.window?.errors || 0) > 0 ? 'var(--cs-danger)' : 'var(--cs-success)' }">
            {{ fmt(summary?.window?.errors) }}
          </div>
          <div class="stat-sub">今日 {{ fmt(summary?.today?.errors) }}</div>
        </UCard>
      </CompatCol>
    </CompatRow>

    <!-- Provider Account breakdown -->
    <UCard class="section-card">
      <template #header>
        <div class="section-header">
          <span>Provider 账号分布</span>
        </div>
      </template>
      <CompatTable :data="byProvider" stripe>
        <CompatTableColumn prop="provider" label="Provider" width="150">
          <template #default="{ row }">
            <CompatTag :type="providerTagType(row.provider)">{{ providerLabel(row.provider) }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="calls" label="调用次数" width="110" sortable />
        <CompatTableColumn prop="models" label="模型数" width="90" sortable />
        <CompatTableColumn prop="total_tok" label="Token 总量" width="140" sortable>
          <template #default="{ row }">{{ fmtK(row.total_tok) }}</template>
        </CompatTableColumn>
        <CompatTableColumn prop="avg_ms" label="平均延时 (ms)" width="140" sortable />
        <CompatTableColumn prop="errors" label="错误" width="100" sortable>
          <template #default="{ row }">
            <CompatTag v-if="row.errors > 0" type="danger" size="small">{{ row.errors }}</CompatTag>
            <span v-else style="color: var(--cs-success)">0</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="用量比例">
          <template #default="{ row }">
            <CompatProgress :percentage="pct(row.total_tok)" :stroke-width="12" />
          </template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <!-- By Factory (用户关心 — 每个工厂消耗) -->
    <UCard class="section-card">
      <template #header>
        <div class="section-header">
          <span>按工厂消耗 (估算计费)</span>
          <CompatTag size="small" type="warning">点击工厂查看模型细分</CompatTag>
        </div>
      </template>
      <CompatTable :data="byFactory" stripe @row-click="onFactoryClick">
        <CompatTableColumn prop="factory_id" label="工厂 ID" width="160" />
        <CompatTableColumn prop="calls" label="调用次数" width="110" sortable />
        <CompatTableColumn prop="total_tok" label="Token 总量" width="140" sortable>
          <template #default="{ row }">
            <strong>{{ fmtK(row.total_tok) }}</strong>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="输入 / 输出" width="170">
          <template #default="{ row }">
            <span style="color: var(--cs-muted)">
              {{ fmtK(row.input_tok) }} / {{ fmtK(row.output_tok) }}
            </span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="models_used" label="模型数" width="90" sortable />
        <CompatTableColumn prop="avg_ms" label="平均延时 (ms)" width="140" sortable />
        <CompatTableColumn prop="errors" label="错误" width="90">
          <template #default="{ row }">
            <CompatTag v-if="row.errors > 0" type="danger" size="small">{{ row.errors }}</CompatTag>
            <span v-else style="color: var(--cs-success)">0</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="last_call_at" label="最后调用" min-width="180">
          <template #default="{ row }">{{ fmtTime(row.last_call_at) }}</template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <!-- By Model -->
    <UCard class="section-card">
      <template #header><span>按模型分布</span></template>
      <CompatTable :data="byModel" stripe>
        <CompatTableColumn prop="provider" label="Provider" width="120">
          <template #default="{ row }">
            <CompatTag :type="providerTagType(row.provider)" size="small">{{ providerLabel(row.provider) }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="model" label="模型 Code" min-width="200" />
        <CompatTableColumn prop="calls" label="调用" width="90" sortable />
        <CompatTableColumn prop="total_tok" label="Token" width="120" sortable>
          <template #default="{ row }">{{ fmtK(row.total_tok) }}</template>
        </CompatTableColumn>
        <CompatTableColumn prop="avg_ms" label="延时 (ms)" width="110" sortable />
        <CompatTableColumn prop="errors" label="错误" width="90">
          <template #default="{ row }">
            <CompatTag v-if="row.errors > 0" type="danger" size="small">{{ row.errors }}</CompatTag>
            <span v-else style="color: var(--cs-success)">0</span>
          </template>
        </CompatTableColumn>
      </CompatTable>
    </UCard>

    <!-- Factory detail drawer -->
    <CompatDrawer v-model="drawerOpen" :title="`${selectedFactory} · 模型细分`" size="55%">
      <CompatTable :data="factoryDetail" stripe>
        <CompatTableColumn prop="provider" label="Provider" width="120">
          <template #default="{ row }">
            <CompatTag :type="providerTagType(row.provider)" size="small">{{ providerLabel(row.provider) }}</CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn prop="model" label="模型" />
        <CompatTableColumn prop="caller" label="调用位置" width="140" />
        <CompatTableColumn prop="calls" label="次数" width="80" />
        <CompatTableColumn prop="total_tok" label="Token" width="120">
          <template #default="{ row }">{{ fmtK(row.total_tok) }}</template>
        </CompatTableColumn>
        <CompatTableColumn prop="avg_ms" label="延时 ms" width="100" />
      </CompatTable>
    </CompatDrawer>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue';
import {
  CompatButton,
  CompatCol,
  CompatDrawer,
  CompatOption,
  CompatProgress,
  CompatRow,
  CompatSelect,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import {
  llmUsageApi,
  type UsageSummary, type ByModelRow, type ByFactoryRow, type ByProviderRow,
} from '@/api/smartbi/llm-usage';

const { notify } = useSystemFeedback();

const days = ref(7);
const loading = ref(false);
const summary = ref<UsageSummary | null>(null);
const byModel = ref<ByModelRow[]>([]);
const byFactory = ref<ByFactoryRow[]>([]);
const byProvider = ref<ByProviderRow[]>([]);

const drawerOpen = ref(false);
const selectedFactory = ref('');
const factoryDetail = ref<any[]>([]);

async function loadAll() {
  loading.value = true;
  try {
    const [s, m, f, p] = await Promise.all([
      llmUsageApi.summary(days.value),
      llmUsageApi.byModel(days.value),
      llmUsageApi.byFactory(days.value),
      llmUsageApi.byProvider(days.value),
    ]);
    // R77: response interceptor (api/request.ts:166) 已 unwrap 成 ApiResponse<T>,
    // 直接访问 .data 而不用 `(s as any)?.data ?? s` band-aid.
    summary.value = s.data ?? null;
    byModel.value = m.data ?? [];
    byFactory.value = f.data ?? [];
    byProvider.value = p.data ?? [];
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : String(e);
    notify.error('加载 LLM 用量失败: ' + msg);
  } finally {
    loading.value = false;
  }
}

async function onFactoryClick(row: ByFactoryRow) {
  selectedFactory.value = row.factory_id;
  drawerOpen.value = true;
  try {
    const r = await llmUsageApi.byFactoryModel(days.value, row.factory_id);
    factoryDetail.value = r.data ?? [];
  } catch (e: unknown) {
    const msg = e instanceof Error ? e.message : String(e);
    notify.error('加载工厂细分失败: ' + msg);
  }
}

function fmt(n?: number | null): string {
  if (n === null || n === undefined) return '-';
  return n.toLocaleString();
}
function fmtK(n?: number | null): string {
  if (n === null || n === undefined) return '-';
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(2) + 'M';
  if (n >= 1_000) return (n / 1_000).toFixed(1) + 'K';
  return String(n);
}
function fmtTime(ts?: string): string {
  if (!ts) return '-';
  const d = new Date(ts);
  return d.toLocaleString('zh-CN');
}
function pct(tok: number): number {
  const total = byProvider.value.reduce((s, r) => s + (r.total_tok || 0), 0);
  if (total === 0) return 0;
  return Math.round((tok / total) * 100);
}
function providerTagType(p: string): 'primary' | 'success' | 'warning' | 'info' | 'danger' {
  if (p === 'aliyun_c') return 'success';
  if (p === 'aliyun_a') return 'primary';
  if (p === 'zhipu') return 'warning';
  if (p === 'deepseek') return 'danger';
  return 'info';
}
function providerLabel(p: string): string {
  const labels: Record<string, string> = {
    aliyun_a: '阿里云 A',
    aliyun_c: '阿里云 C',
    aliyun_b: '阿里云 B (已停用)',
    zhipu: '智谱',
    deepseek: 'DeepSeek 付费',
    dashscope: 'DashScope (未分账号)',
  };
  return labels[p] || p;
}

onMounted(loadAll);
</script>

<style scoped>
.llm-usage-page { padding: 16px; }
.page-header {
  display: flex; justify-content: space-between; align-items: center;
  margin-bottom: 16px;
}
.page-header h2 { margin: 0; }
.controls { display: flex; gap: 8px; }
.summary-row { margin-bottom: 16px; }
.summary-card { transition: box-shadow 0.2s; }
.summary-card:hover { box-shadow: var(--cs-shadow); }
.stat-title { color: var(--cs-muted); font-size: 14px; margin-bottom: 8px; }
.stat-value { font-size: 28px; font-weight: 600; color: var(--cs-text); }
.stat-sub { color: var(--cs-muted); font-size: 12px; margin-top: 4px; }
.section-card { margin-bottom: 16px; }
.section-header {
  display: flex; justify-content: space-between; align-items: center;
}
.error-card { border-left: 3px solid var(--cs-danger); }
</style>
