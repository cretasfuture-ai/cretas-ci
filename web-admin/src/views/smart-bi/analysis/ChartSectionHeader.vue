<template>
  <div class="chart-section-header">
    <h3>数据可视化</h3>
    <div class="chart-section-actions">
      <span v-if="hasData && !layoutEditMode" class="drill-hint">点击图表数据点可下钻分析</span>
      <!-- 刷新分析按钮 -->
      <CompatButton
        v-if="hasData"
        icon="i-lucide-refresh-cw"
        size="small"
        :loading="refreshing"
        @click="$emit('refresh')"
        style="margin-left: 8px;"
      >刷新分析</CompatButton>
      <!-- Q2: Auto-refresh dropdown -->
      <CompatDropdown
        v-if="hasData"
        @command="(v: unknown) => $emit('set-auto-refresh', v as number)"
        trigger="click"
        style="margin-left: 4px;"
      >
        <CompatButton size="small" icon="i-lucide-timer" :type="autoRefreshInterval > 0 ? 'success' : 'default'">
          {{ autoRefreshInterval > 0 ? `${autoRefreshInterval / 1000}s` : '自动' }}
        </CompatButton>
        <template #dropdown>
          <CompatDropdownMenu>
            <CompatDropdownItem :command="0">关闭自动刷新</CompatDropdownItem>
            <CompatDropdownItem :command="30000">每 30 秒</CompatDropdownItem>
            <CompatDropdownItem :command="60000">每 1 分钟</CompatDropdownItem>
            <CompatDropdownItem :command="300000">每 5 分钟</CompatDropdownItem>
          </CompatDropdownMenu>
        </template>
      </CompatDropdown>
      <!-- P6: 编排模式切换 -->
      <CompatSwitch
        v-if="hasData"
        :model-value="layoutEditMode"
        @update:model-value="(v: unknown) => $emit('update:layoutEditMode', !!v)"
        active-text="编排"
        inactive-text="标准"
        size="small"
        style="margin-left: 12px;"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import {
  CompatButton,
  CompatDropdown,
  CompatDropdownItem,
  CompatDropdownMenu,
  CompatSwitch,
} from '@/components/compat';

defineProps<{
  hasData: boolean;
  refreshing: boolean;
  layoutEditMode: boolean;
  autoRefreshInterval: number;
}>();

defineEmits<{
  (e: 'refresh'): void;
  (e: 'set-auto-refresh', interval: number): void;
  (e: 'update:layoutEditMode', value: boolean): void;
}>();
</script>
