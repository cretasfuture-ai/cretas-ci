<script setup lang="ts">
import { onMounted, ref } from 'vue';
import {
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatPagination,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { useSchedulingFeedback } from '../../schedulingFeedback';
import { vReveal } from '@/composables/useReveal';
import { deleteStoreMaster, listStoreMaster, updateStoreMaster, type StoreMaster } from '@/api/logistics';
import { useAuthStore } from '@/store/modules/auth';

const { notify, confirmBox } = useSchedulingFeedback();

// 门店库 —— 记忆每家门店的坐标/区域，导入或手动录入时按门店名复用，不必每天重新地理编码。
// 农村地址容易编错，可在此一次性修正坐标，之后所有排线永久用修正后的坐标（客户"录一次"核心诉求）。

const authStore = useAuthStore();
const loading = ref(false);
const rows = ref<StoreMaster[]>([]);
const total = ref(0);
const page = ref(0);
const size = ref(20);
const keyword = ref('');

async function load(): Promise<void> {
  const factoryId = authStore.factoryId;
  if (!factoryId) return;
  loading.value = true;
  try {
    const res = await listStoreMaster(factoryId, { page: page.value, size: size.value, keyword: keyword.value.trim() || undefined });
    rows.value = res.data?.content ?? [];
    total.value = res.data?.totalElements ?? 0;
  } catch {
    notify.error('加载门店库失败');
  } finally {
    loading.value = false;
  }
}

function onSearch(): void {
  page.value = 0;
  void load();
}

function onPage(p: number): void {
  page.value = p - 1;
  void load();
}

const sourceLabel: Record<string, string> = { GEOCODED: '自动定位', MANUAL: '手工修正', IMPORT: '导入带入' };
function coordText(r: StoreMaster): string {
  if (r.longitude == null || r.latitude == null) return '未定位';
  return `${Number(r.longitude).toFixed(5)}, ${Number(r.latitude).toFixed(5)}`;
}

// ==================== 修正坐标 ====================
const editVisible = ref(false);
const editForm = ref<{ id: string; storeName: string; address: string; areaCode: string; longitude: string; latitude: string; version: number }>({
  id: '', storeName: '', address: '', areaCode: '', longitude: '', latitude: '', version: 0,
});

function openEdit(r: StoreMaster): void {
  editForm.value = {
    id: r.id,
    storeName: r.storeName,
    address: r.address ?? '',
    areaCode: r.areaCode ?? '',
    longitude: r.longitude == null ? '' : String(r.longitude),
    latitude: r.latitude == null ? '' : String(r.latitude),
    version: r.version,
  };
  editVisible.value = true;
}

async function saveEdit(): Promise<void> {
  const factoryId = authStore.factoryId;
  if (!factoryId) return;
  const f = editForm.value;
  const lonSet = f.longitude.trim() !== '';
  const latSet = f.latitude.trim() !== '';
  if (lonSet !== latSet) {
    notify.warning('经度和纬度必须同时填写或同时留空');
    return;
  }
  try {
    await updateStoreMaster(factoryId, f.id, {
      longitude: lonSet ? Number(f.longitude) : null,
      latitude: latSet ? Number(f.latitude) : null,
      areaCode: f.areaCode.trim() || null,
      address: f.address.trim() || null,
      version: f.version,
    });
    notify.success(`${f.storeName} 已更新`);
    editVisible.value = false;
    await load();
  } catch {
    notify.error('保存失败，请重试');
  }
}

async function removeStore(r: StoreMaster): Promise<void> {
  try {
    await confirmBox(`确认从门店库删除「${r.storeName}」？下次导入该门店会重新地理编码。`, '删除门店', {
      confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning',
    });
  } catch {
    return;
  }
  const factoryId = authStore.factoryId;
  if (!factoryId) return;
  try {
    await deleteStoreMaster(factoryId, r.id);
    notify.success('已删除');
    await load();
  } catch {
    notify.error('删除失败');
  }
}

onMounted(load);
</script>

<template>
  <main class="stores-page">
    <header class="page-header">
      <div>
        <h1>门店库</h1>
        <p>记忆每家门店的坐标与区域。导入或手动录入时按门店名自动复用，不必每天重新定位；农村地址编错可在此一次性修正，永久生效。</p>
      </div>
    </header>

    <UCard v-reveal="0">
      <div class="toolbar">
        <CompatInput
          v-model="keyword"
          placeholder="搜索门店名"
          clearable
          style="width: 240px"
          @keyup.enter="onSearch"
          @clear="onSearch"
        />
        <CompatButton type="primary" @click="onSearch">搜索</CompatButton>
        <span class="count">共 {{ total }} 家门店</span>
      </div>

      <CompatTable class="stores-table" :loading="loading" :data="rows" stripe>
        <CompatTableColumn prop="storeName" label="门店名称" min-width="160" />
        <CompatTableColumn prop="address" label="地址" min-width="220"><template #default="{ row }">{{ row.address || '—' }}</template></CompatTableColumn>
        <CompatTableColumn label="区域" min-width="90"><template #default="{ row }">{{ row.areaCode || '—' }}</template></CompatTableColumn>
        <CompatTableColumn label="坐标" min-width="180">
          <template #default="{ row }">
            <span :class="{ unlocated: row.longitude == null }">{{ coordText(row) }}</span>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="来源" min-width="100">
          <template #default="{ row }">
            <CompatTag :type="row.source === 'MANUAL' ? 'success' : row.source === 'IMPORT' ? 'warning' : 'info'" effect="plain" size="small">
              {{ sourceLabel[row.source] || row.source }}
            </CompatTag>
          </template>
        </CompatTableColumn>
        <CompatTableColumn label="操作" min-width="130" fixed="right">
          <template #default="{ row }">
            <CompatButton link type="primary" @click="openEdit(row)">修正</CompatButton>
            <CompatButton link type="danger" @click="removeStore(row)">删除</CompatButton>
          </template>
        </CompatTableColumn>
      </CompatTable>

      <div class="pager">
        <CompatPagination
          layout="prev, pager, next"
          :total="total"
          :page-size="size"
          :current-page="page + 1"
          @current-change="onPage"
        />
      </div>
    </UCard>

    <CompatDialog v-model="editVisible" :title="`修正门店 · ${editForm.storeName}`" width="460px">
      <CompatForm label-width="90px" size="small">
        <CompatFormItem label="地址"><CompatInput v-model="editForm.address" placeholder="配送地址" /></CompatFormItem>
        <CompatFormItem label="区域"><CompatInput v-model="editForm.areaCode" placeholder="如：园区" /></CompatFormItem>
        <CompatFormItem label="经度"><CompatInput v-model="editForm.longitude" placeholder="如：120.7300000" /></CompatFormItem>
        <CompatFormItem label="纬度"><CompatInput v-model="editForm.latitude" placeholder="如：31.3200000" /></CompatFormItem>
        <p class="dialog-hint">经度、纬度必须同时填写或同时留空。修正后来源标记为「手工修正」，之后所有排线永久使用此坐标。</p>
      </CompatForm>
      <template #footer>
        <CompatButton @click="editVisible = false">取消</CompatButton>
        <CompatButton type="primary" @click="saveEdit">保存</CompatButton>
      </template>
    </CompatDialog>
  </main>
</template>

<style scoped lang="scss">
.stores-page { display: grid; gap: 20px; max-width: 1440px; min-height: 100%; padding: 24px; margin: 0 auto; background: var(--cs-surface-subtle); }
.page-header h1 { margin: 0; color: var(--cs-text); font-size: 24px; } .page-header p { margin: 8px 0 0; max-width: 760px; color: var(--cs-muted); line-height: 1.6; }
.toolbar { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; } .toolbar .count { margin-left: auto; color: var(--cs-muted); font-size: 13px; font-variant-numeric: tabular-nums; }
.pager { display: flex; justify-content: flex-end; margin-top: 14px; }
.unlocated { color: var(--cs-danger); }
.dialog-hint { margin: 4px 0 0; color: var(--cs-muted); font-size: 12.5px; line-height: 1.5; }
.stores-table { font-variant-numeric: tabular-nums; }
@media (max-width: 720px) { .stores-page { padding: 16px; } }
</style>
