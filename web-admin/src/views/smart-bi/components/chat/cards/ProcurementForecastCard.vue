<template>
  <div class="procurement-forecast-card">
    <h4>采购预测</h4>
    <div class="summary">
      <span class="stat">预测 {{ data.days_planned ?? 0 }} 天</span>
      <span class="divider">|</span>
      <span class="stat">预计总营收: <strong class="revenue">¥{{ formatNum(data.total_forecast_revenue) }}</strong></span>
      <span class="divider">|</span>
      <span class="stat">预计总客数: {{ formatNum(data.total_forecast_covers) }} 人</span>
    </div>
    <CompatTable v-if="plan.length" :data="plan" size="small" stripe>
      <CompatTableColumn prop="day" label="日期/星期" width="120" />
      <CompatTableColumn label="预测营收" align="right" width="120">
        <template #default="{ row }">
          <strong>¥{{ formatNum(row.forecast_revenue) }}</strong>
        </template>
      </CompatTableColumn>
      <CompatTableColumn label="预测客数" align="right" width="100">
        <template #default="{ row }">{{ formatNum(row.forecast_covers) }} 人</template>
      </CompatTableColumn>
      <CompatTableColumn label="节假日系数" align="center" width="100">
        <template #default="{ row }">
          <CompatTag v-if="row.holiday_multiplier !== 1.0" type="warning" size="small">
            ×{{ row.holiday_multiplier }}
          </CompatTag>
          <span v-else class="normal">正常</span>
        </template>
      </CompatTableColumn>
    </CompatTable>
    <div class="total-row">
      <span>合计预测营收: <strong class="revenue">¥{{ formatNum(data.total_forecast_revenue) }}</strong></span>
    </div>
    <p v-if="data.note" class="note">{{ data.note }}</p>
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue';
import { CompatTable, CompatTableColumn, CompatTag } from '@/components/compat';
const props = defineProps<{ data: Record<string, unknown> }>();
const plan = computed(() => (props.data?.daily_plan as Array<Record<string, unknown>>) ?? []);
function formatNum(v: unknown): string {
  return Number(v || 0).toLocaleString();
}
</script>
<style scoped>
.procurement-forecast-card { padding: 12px; }
.summary { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 12px; font-size: 13px; color: #606266; }
.stat { font-weight: 500; }
.divider { color: #dcdfe6; }
.revenue { color: var(--cs-primary); font-size: 15px; }
.normal { color: var(--cs-muted); font-size: 12px; }
.total-row { margin-top: 10px; padding: 8px 12px; background: #f0f7ff; border-radius: 4px; font-size: 13px; }
.note { margin-top: 10px; font-size: 12px; color: var(--cs-muted); font-style: italic; }
</style>
