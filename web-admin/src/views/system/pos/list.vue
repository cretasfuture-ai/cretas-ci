<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from '@/store/modules/auth';
import { get, post, del } from '@/api/request';
import {
  CompatAlert,
  CompatButton,
  CompatDescriptions,
  CompatDescriptionsItem,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatOption,
  CompatSelect,
  CompatSwitch,
  CompatTag,
} from '@/components/compat';
import { useSystemFeedback } from '../systemFeedback';
import type { TableRow } from '@/types/api';

const authStore = useAuthStore();
const { notify, confirmBox } = useSystemFeedback();
const factoryId = computed(() => authStore.factoryId);

const loading = ref(false);
const connections = ref<TableRow[]>([]);
const dialogVisible = ref(false);
const testLoading = ref<Record<string, boolean>>({});
const syncLoading = ref<Record<string, boolean>>({});

const brandMap: Record<string, { name: string; color: string }> = {
  KERUYUN: { name: '客如云', color: '#ff6600' },
  ERWEIHUO: { name: '二维火', color: '#e63946' },
  YINBAO: { name: '银豹', color: '#2a9d8f' },
  MEITUAN: { name: '美团', color: '#ffd60a' },
  HUALALA: { name: '哗啦啦', color: '#457b9d' },
};

const form = ref({
  brand: 'KERUYUN',
  connectionName: '',
  appKey: '',
  appSecret: '',
  posStoreId: '',
  remark: '',
});

onMounted(() => loadConnections());

async function loadConnections() {
  if (!factoryId.value) return;
  loading.value = true;
  try {
    const res = await get(`/${factoryId.value}/pos/connections`);
    if (res.success) {
      connections.value = Array.isArray(res.data) ? res.data : [];
    } else {
      notify.error(res.message || '加载失败');
    }
  } catch { /* axios interceptor already displayed error toast */ }
  finally { loading.value = false; }
}

function resetForm() {
  form.value = { brand: 'KERUYUN', connectionName: '', appKey: '', appSecret: '', posStoreId: '', remark: '' };
}

async function handleCreate() {
  if (!form.value.connectionName?.trim()) return notify.warning('请填写连接名称');
  if (!form.value.appKey?.trim()) return notify.warning('请填写 App Key');
  try {
    const res = await post(`/${factoryId.value}/pos/connections`, form.value);
    if (res.success) { notify.success('创建成功'); resetForm(); dialogVisible.value = false; loadConnections(); }
    else { notify.error(res.message || '创建失败'); }
  } catch { /* axios interceptor already displayed error toast */ }
}

async function handleDelete(id: string) {
  try {
    await confirmBox('确认删除此POS连接？', '提示');
    const res = await del(`/${factoryId.value}/pos/connections/${id}`);
    if (res.success) { notify.success('删除成功'); loadConnections(); }
    else { notify.error(res.message || '删除失败'); }
  } catch (e) {
    // Interceptor shows specific toast; dedupe fallback
    if (e !== 'cancel') console.error('[失败]', e);
  }
}

async function handleToggle(id: string, active: boolean) {
  try {
    const res = await post(`/${factoryId.value}/pos/connections/${id}/toggle`, undefined, { params: { active } } as TableRow);
    if (res.success) { notify.success(active ? '已启用' : '已停用'); loadConnections(); }
    else { notify.error(res.message || '操作失败'); }
  } catch { /* axios interceptor already displayed error toast */ }
}

async function handleTest(id: string) {
  testLoading.value[id] = true;
  try {
    const res = await post(`/${factoryId.value}/pos/connections/${id}/test`);
    if (res.success) {
      notify.success('连接测试成功');
    } else {
      notify.error(res.message || '连接测试失败');
    }
  } catch { /* axios interceptor already displayed error toast */ }
  finally { testLoading.value[id] = false; }
}

async function handleSync(id: string) {
  syncLoading.value[id] = true;
  try {
    const res = await post(`/${factoryId.value}/pos/connections/${id}/sync`);
    if (res.success) {
      const count = Array.isArray(res.data) ? res.data.length : 0;
      notify.success(`同步完成，获取 ${count} 条订单`);
    } else {
      notify.error(res.message || '同步失败');
    }
  } catch { /* axios interceptor already displayed error toast */ }
  finally { syncLoading.value[id] = false; }
}
</script>

<template>
  <div class="page-wrapper">
    <UCard class="page-card" :ui="{ header: 'px-5 py-4 border-b border-[var(--cs-border)]', body: 'flex-1 p-5 overflow-y-auto' }">
      <template #header>
        <div class="card-header">
          <div class="header-left">
            <span class="page-title">POS集成管理</span>
            <span class="data-count">{{ connections.length }} 个连接</span>
          </div>
          <div class="header-right">
            <CompatButton type="primary" icon="i-lucide-plus" @click="dialogVisible = true">新建连接</CompatButton>
            <CompatButton icon="i-lucide-refresh-cw" @click="loadConnections">刷新</CompatButton>
          </div>
        </div>
      </template>

      <div v-if="connections.length === 0 && !loading" class="pos-onboarding">
        <div class="onboarding-hero">
          <div class="hero-title">接入你的 POS 系统</div>
          <div class="hero-desc">
            配置完成后, 系统会自动同步 POS 订单、菜品、门店数据到 SmartBI,
            你就可以在 <b>经营驾驶舱</b>、<b>菜品四象限</b>、<b>门店对比</b> 等看板中看到实时分析。
          </div>
          <CompatButton type="primary" size="large" icon="i-lucide-plus"
            @click="dialogVisible = true" style="margin-top: 16px">
            立即接入 POS
          </CompatButton>
        </div>

        <div class="brand-list">
          <div class="brand-list-title">支持接入以下 POS 品牌:</div>
          <div class="brand-grid">
            <div v-for="(v, k) in brandMap" :key="k" class="brand-card">
              <div class="brand-tag" :style="{ backgroundColor: v.color }">{{ v.name }}</div>
              <div class="brand-hint">{{
                k === 'KERUYUN' ? '适合中大型连锁' :
                k === 'ERWEIHUO' ? '适合快餐/茶饮' :
                k === 'YINBAO' ? '适合小型餐厅' :
                k === 'MEITUAN' ? '美团外卖/点评订单' :
                '大型连锁定制'
              }}</div>
            </div>
          </div>
          <div class="brand-faq">
 <div> 需要在 POS 厂商后台申请 App Key / App Secret 凭证</div>
 <div> 集成后每 15 分钟自动同步, 也可手动触发"同步"按钮</div>
 <div> 如未看到你用的 POS 品牌, 请提工单支持对接</div>
          </div>
        </div>
      </div>

      <div v-else class="connection-grid">
        <UCard v-for="conn in connections" :key="conn.id" class="conn-card">
          <div class="conn-header">
            <div class="conn-brand">
              <CompatTag effect="dark" size="small" :style="{ backgroundColor: brandMap[conn.brand]?.color || 'var(--cs-muted)', color: '#fff' }">
                {{ brandMap[conn.brand]?.name || conn.brand }}
              </CompatTag>
              <span class="conn-name">{{ conn.connectionName }}</span>
            </div>
            <CompatSwitch :model-value="conn.isActive" @change="(val: string | number | boolean) => handleToggle(conn.id, Boolean(val))" />
          </div>

          <CompatDescriptions :column="2" size="small" border style="margin-top: 12px">
            <CompatDescriptionsItem label="App Key">{{ conn.appKey ? '***' + conn.appKey.slice(-4) : '-' }}</CompatDescriptionsItem>
            <CompatDescriptionsItem label="门店ID">{{ conn.posStoreId || '-' }}</CompatDescriptionsItem>
            <CompatDescriptionsItem label="最近同步">{{ conn.lastSyncAt ? conn.lastSyncAt.replace('T', ' ').substring(0, 19) : '从未同步' }}</CompatDescriptionsItem>
            <CompatDescriptionsItem label="状态">
              <CompatTag :type="conn.isActive ? 'success' : 'info'" size="small">
                {{ conn.isActive ? '已启用' : '已停用' }}
              </CompatTag>
            </CompatDescriptionsItem>
          </CompatDescriptions>

          <div v-if="conn.lastError" class="conn-error">
            <CompatAlert :title="conn.lastError" type="error" :closable="false" show-icon />
          </div>

          <div class="conn-actions">
            <CompatButton type="primary" size="small" icon="i-lucide-link" :loading="testLoading[conn.id]"
              @click="handleTest(conn.id)">测试连接</CompatButton>
            <CompatButton type="warning" size="small" :loading="syncLoading[conn.id]"
              @click="handleSync(conn.id)">手动同步</CompatButton>
            <CompatButton type="danger" size="small" icon="i-lucide-trash-2"
              @click="handleDelete(conn.id)">删除</CompatButton>
          </div>
        </UCard>
      </div>
    </UCard>

    <CompatDialog v-model="dialogVisible" title="新建POS连接" width="520px" destroy-on-close>
      <CompatForm :model="form" label-width="100px">
        <CompatFormItem label="POS品牌">
          <CompatSelect v-model="form.brand" style="width: 100%">
            <CompatOption v-for="(v, k) in brandMap" :key="k" :label="v.name" :value="k" />
          </CompatSelect>
        </CompatFormItem>
        <CompatFormItem label="连接名称" required><CompatInput v-model="form.connectionName" placeholder="如：白垩纪-客如云POS" /></CompatFormItem>
        <CompatFormItem label="App Key" required><CompatInput v-model="form.appKey" /></CompatFormItem>
        <CompatFormItem label="App Secret"><CompatInput v-model="form.appSecret" type="password" show-password /></CompatFormItem>
        <CompatFormItem label="门店ID"><CompatInput v-model="form.posStoreId" placeholder="POS系统中的门店标识" /></CompatFormItem>
        <CompatFormItem label="备注"><CompatInput v-model="form.remark" type="textarea" :rows="2" /></CompatFormItem>
      </CompatForm>
      <template #footer>
        <CompatButton @click="dialogVisible = false">取消</CompatButton>
        <CompatButton type="primary" @click="handleCreate">创建</CompatButton>
      </template>
    </CompatDialog>
  </div>
</template>

<style lang="scss" scoped>
.page-wrapper { height: 100%; width: 100%; display: flex; flex-direction: column; }
.page-card { flex: 1; display: flex; flex-direction: column; }
.card-header { display: flex; justify-content: space-between; align-items: center;
  .header-left { display: flex; align-items: baseline; gap: 12px;
    .page-title { font-size: 16px; font-weight: 600; color: var(--cs-text); }
    .data-count { font-size: 13px; color: var(--cs-muted); }
  }
  .header-right { display: flex; gap: 8px; }
}
.connection-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(480px, 100%), 1fr)); gap: 16px; }
.conn-card {
  transition: box-shadow 0.2s;
  &:hover { box-shadow: var(--cs-shadow); }
  .conn-header { display: flex; justify-content: space-between; align-items: center; }
  .conn-brand { display: flex; align-items: center; gap: 8px;
    .conn-name { font-weight: 600; font-size: 15px; }
  }
  .conn-error { margin-top: 12px; }
  .conn-actions { display: flex; gap: 8px; margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--cs-border); }
}

// Empty-state onboarding (Apr 24 2026 — P0-C: rich entry replaces empty state)
.pos-onboarding {
  padding: 32px 20px 40px;
  .onboarding-hero {
    text-align: center;
    padding-bottom: 28px;
    border-bottom: 1px dashed var(--cs-border);
    .hero-title { font-size: 20px; font-weight: 600; color: var(--cs-text); margin-bottom: 12px; }
    .hero-desc { font-size: 14px; color: var(--cs-muted); line-height: 1.8; max-width: 680px; margin: 0 auto; b { color: var(--cs-primary); } }
  }
  .brand-list {
    margin-top: 24px;
    .brand-list-title { font-size: 14px; font-weight: 600; color: var(--cs-text); margin-bottom: 14px; }
    .brand-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px; margin-bottom: 20px; }
    .brand-card { border: 1px solid var(--cs-border); border-radius: 6px; padding: 14px; background: var(--cs-surface-subtle);
      .brand-tag { display: inline-block; color: white; padding: 3px 10px; border-radius: 4px; font-size: 13px; font-weight: 600; margin-bottom: 8px; }
      .brand-hint { font-size: 12px; color: var(--cs-muted); line-height: 1.5; }
    }
    .brand-faq { font-size: 12px; color: var(--cs-muted); line-height: 1.9; padding-top: 12px; border-top: 1px solid var(--cs-border); }
  }
}
</style>
