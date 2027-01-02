<script setup lang="ts">
/**
 * 待确认入库调拨 widget — 客户 2026-07-30 反馈「调拨单有问题, 审核后 库存没有过来」。
 *
 * 同厂调拨审批通过后状态停在 APPROVED, 库存<b>并没有</b>过账; 必须再回单据点一次
 * 「确认调拨入库」, TransferServiceImpl#confirmTransfer 的 intraFactory 分支才会
 * 扣减调出仓、在调入仓建批次。客户把「已批准」理解成办完了, 实测 3 张单卡在 APPROVED,
 * 最早一张卡了 6 周 —— 期间调出仓货没少、调入仓货没到。
 *
 * 防呆 Rule 5 (dead-end 改导航): 首页主动把"还差一步"的单子摆出来 + 一键跳去确认。
 * 只对能处理它的人显示 (仓储角色 / 工厂超管), 且无待办时整块隐藏, 不打扰其他角色。
 */
import { ref, onMounted, computed } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/store/modules/auth';
import { get } from '@/api/request';
import { useT } from '@/i18n-pilot/useT';
import {
  CompatAlert, CompatBadge, CompatButton,
  CompatTable, CompatTableColumn,
} from '@/components/compat';

interface TransferRow {
  id: string;
  transferNumber: string;
  status: string;
  sourceFactoryId?: string | null;
  targetFactoryId?: string | null;
  sourceWarehouseId?: string | null;
  targetWarehouseId?: string | null;
  transferDate?: string | null;
}

const router = useRouter();
const { t } = useT();
const authStore = useAuthStore();
const factoryId = computed(() => authStore.factoryId);

const rows = ref<TransferRow[]>([]);
const loading = ref(false);
const loadError = ref<string | null>(null);
const warehouseNames = ref<Record<string, string>>({});

/** 仅对能执行「确认入库」的角色显示; 其他角色看到也没用, 徒增噪音。 */
const roleAllowed = computed(() =>
  authStore.hasRole(['factory_super_admin', 'warehouse_manager', 'warehouse_admin']));

/** 无待办时整块隐藏 (与 PendingApprovalsWidget 同策略)。 */
const visible = computed(() => roleAllowed.value && rows.value.length > 0);

function warehouseName(id?: string | null): string {
  if (!id) return '';
  return warehouseNames.value[id] || '';
}

/**
 * 仓库名的诚实回落。
 *
 * <p>🔴 原来写的是 `warehouseName(id) || '调出仓'` —— 解析不出就摆一个通用词。
 * 2026-08-02 六膳门 prod 实测：TRF-20260617-7580 显示「调出仓 → 调入仓」，
 * 而<b>全库没有任何仓库叫这两个名字</b>。用户看到的是一对不存在的仓库名，
 * 且与旁边两行真名（「主仓 → 生产仓」）长得一样，分不出哪个是真的。
 *
 * <p>根因不是数据脏：这张单是 HQ_TO_BRANCH（跨工厂类型），仓库字段本就允许为空
 * （只有 WAREHOUSE_TO_WAREHOUSE 才强制选仓库，见 TransferServiceImpl 的创建校验）。
 * 所以「没有仓库」是合法状态，要如实说，不是拿个词盖住。
 */
function warehouseLabel(id?: string | null): string {
  if (!id) return t('warehouse.pendingTransfer.unspecified');
  return warehouseNames.value[id] || t('warehouse.pendingTransfer.unknown', { id: id.slice(0, 8) });
}

async function loadWarehouses(): Promise<void> {
  // 路径是 /{factoryId}/factory/warehouses —— 少写 /factory 会让首页弹
  // 「请求的接口不存在 (GET /LIUSHANMEN/warehouses)」(2026-07-30 实测踩过)。
  // _silent: 首页可选 widget 自身失败绝不能弹全局 toast 打扰用户 (全局拦截器默认会弹)。
  try {
    const res = await get<Array<{ id: string; name: string }>>(
      `/${factoryId.value}/factory/warehouses`, { _silent: true });
    if (res.success && Array.isArray(res.data)) {
      const map: Record<string, string> = {};
      for (const w of res.data) map[w.id] = w.name;
      warehouseNames.value = map;
    }
  } catch {
    // 仓名只用于让提示更好懂, 拿不到就退化成不显示仓名, 不影响主功能。
  }
}

async function load(): Promise<void> {
  if (!factoryId.value || !roleAllowed.value) return;
  loading.value = true;
  loadError.value = null;
  try {
    const resp = await get<{ content?: TransferRow[] } | TransferRow[]>(
      `/${factoryId.value}/transfers`,
      { params: { status: 'APPROVED', page: 1, size: 50 }, _silent: true });
    if (resp.success && resp.data) {
      const list = Array.isArray(resp.data) ? resp.data : (resp.data.content || []);
      // 只留同厂调拨: 跨厂 APPROVED 的下一步是发运/签收, 不是确认入库, 混在一起会误导。
      rows.value = list.filter((r) => String(r.status) === 'APPROVED'
        && String(r.sourceFactoryId || '') === String(r.targetFactoryId || ''));
      if (rows.value.length > 0) await loadWarehouses();
    } else {
      loadError.value = resp.message || '';
    }
  } catch (e: unknown) {
    // 静默降级 — widget 不应阻断首页渲染。
    loadError.value = e instanceof Error ? e.message : '';
  } finally {
    loading.value = false;
  }
}

function goConfirm(row: TransferRow): void {
  router.push(`/transfer/${row.id}`);
}

onMounted(() => { load(); });
</script>

<template>
  <UCard v-if="visible" class="pending-transfer-widget" v-loading="loading">
    <template #header>
      <div class="widget-header">
        <span class="title">
          {{ t('warehouse.pendingTransfer.title') }}
          <CompatBadge :value="rows.length" class="count-badge" type="warning" />
        </span>
        <CompatButton type="primary" link :loading="loading" @click="load">{{ t('warehouse.pendingTransfer.refresh') }}</CompatButton>
      </div>
    </template>

    <CompatAlert
      type="warning" show-icon :closable="false" style="margin-bottom: 12px"
      :title="t('warehouse.pendingTransfer.warning')"
      :description="t('warehouse.pendingTransfer.instructions')" />

    <CompatAlert v-if="loadError !== null" :title="loadError || t('warehouse.pendingTransfer.loadFailed')" type="warning" show-icon :closable="false"
      style="margin-bottom: 12px" />

    <CompatTable :data="rows" stripe size="small">
      <CompatTableColumn prop="transferNumber" :label="t('warehouse.pendingTransfer.number')" min-width="170" />
      <CompatTableColumn :label="t('warehouse.pendingTransfer.direction')" min-width="200">
        <template #default="{ row }">
          {{ warehouseLabel(row.sourceWarehouseId) }} → {{ warehouseLabel(row.targetWarehouseId) }}
        </template>
      </CompatTableColumn>
      <CompatTableColumn prop="transferDate" :label="t('warehouse.pendingTransfer.date')" width="120" />
      <CompatTableColumn :label="t('warehouse.pendingTransfer.actions')" width="120" align="center">
        <template #default="{ row }">
          <CompatButton type="success" link size="small" @click="goConfirm(row)">{{ t('warehouse.pendingTransfer.confirm') }}</CompatButton>
        </template>
      </CompatTableColumn>
    </CompatTable>
  </UCard>
</template>

<style lang="scss" scoped>
.pending-transfer-widget { margin-bottom: 16px; }
.widget-header { display: flex; justify-content: space-between; align-items: center; }
.widget-header .title { font-weight: 600; display: inline-flex; align-items: center; gap: 8px; }
.count-badge { margin-left: 4px; }
</style>
