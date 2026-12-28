<template>
  <div class="chart-section-header">
    <h3>{{ t('common.sbi.excel.visualization') }}</h3>
    <div class="chart-section-actions">
      <span v-if="hasData && !layoutEditMode" class="drill-hint">{{ t('common.sbi.excel.drillHint') }}</span>
      <!-- 刷新分析按钮 -->
      <CompatButton
        v-if="hasData"
        icon="i-lucide-refresh-cw"
        size="small"
        :loading="refreshing"
        @click="$emit('refresh')"
        style="margin-left: 8px;"
      >{{ t('common.sbi.excel.refreshAnalysis') }}</CompatButton>
      <!-- Q2: Auto-refresh dropdown -->
      <CompatDropdown
        v-if="hasData"
        @command="(v: unknown) => $emit('set-auto-refresh', v as number)"
        trigger="click"
        style="margin-left: 4px;"
      >
        <CompatButton size="small" icon="i-lucide-timer" :type="autoRefreshInterval > 0 ? 'success' : 'default'">
          {{ autoRefreshInterval > 0 ? `${autoRefreshInterval / 1000}s` : t('common.sbi.excel.auto') }}
        </CompatButton>
        <template #dropdown>
          <CompatDropdownMenu>
            <CompatDropdownItem :command="0">{{ t('common.sbi.excel.autoOff') }}</CompatDropdownItem>
            <CompatDropdownItem :command="30000">{{ t('common.sbi.excel.auto30s') }}</CompatDropdownItem>
            <CompatDropdownItem :command="60000">{{ t('common.sbi.excel.auto1m') }}</CompatDropdownItem>
            <CompatDropdownItem :command="300000">{{ t('common.sbi.excel.auto5m') }}</CompatDropdownItem>
          </CompatDropdownMenu>
        </template>
      </CompatDropdown>
      <!-- P6: 编排模式切换 -->
      <CompatSwitch
        v-if="hasData"
        :model-value="layoutEditMode"
        @update:model-value="(v: unknown) => $emit('update:layoutEditMode', !!v)"
        :active-text="t('common.sbi.excel.layoutEdit')"
        :inactive-text="t('common.sbi.excel.layoutStandard')"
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
import { useT } from '@/i18n-pilot/useT';

const { t } = useT();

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
