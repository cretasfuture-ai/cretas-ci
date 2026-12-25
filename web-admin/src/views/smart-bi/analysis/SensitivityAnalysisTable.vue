<template>
  <div v-if="rows.length" class="sensitivity-analysis-section">
    <h4 style="margin: 16px 0 8px; color: var(--cs-text); font-size: 14px;">
      <CompatIcon style="margin-right: 4px; vertical-align: middle;" icon="i-lucide-triangle-alert" />
      关键驱动因素敏感性分析
    </h4>
    <CompatTable
      :data="rows"
      size="small"
      stripe
      :border="false"
      style="width: 100%;"
    >
      <CompatTableColumn prop="factor" label="驱动因素" min-width="120">
        <template #default="{ row }">{{ row.factor || '-' }}</template>
      </CompatTableColumn>
      <CompatTableColumn prop="current_value" label="当前值" min-width="100">
        <template #default="{ row }">{{ row.current_value || '-' }}</template>
      </CompatTableColumn>
      <CompatTableColumn prop="impact_description" label="变动影响" min-width="240">
        <template #default="{ row }">{{ row.impact_description || '-' }}</template>
      </CompatTableColumn>
    </CompatTable>
  </div>
</template>

<script setup lang="ts">
import { CompatIcon, CompatTable, CompatTableColumn } from '@/components/compat';

interface SensitivityRow {
  factor: string;
  current_value: string;
  impact_description: string;
}

defineProps<{
  rows: SensitivityRow[];
}>();
</script>
