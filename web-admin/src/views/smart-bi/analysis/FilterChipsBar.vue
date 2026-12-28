<template>
  <div class="global-filter-bar">
    <CompatIcon class="filter-bar-icon" icon="i-lucide-filter" />
    <CompatSelect
      :model-value="dimension"
      :placeholder="t('common.sbi.excel.dimensionFilter')"
      size="small"
      clearable
      filterable
      style="width: 140px"
      @update:model-value="onDimensionChange"
    >
      <CompatOption
        v-for="col in availableDimensions"
        :key="col"
        :label="col"
        :value="col"
      />
    </CompatSelect>
    <CompatSelect
      v-if="dimension"
      :model-value="values"
      :placeholder="t('common.sbi.excel.selectValues')"
      size="small"
      multiple
      filterable
      collapse-tags
      collapse-tags-tooltip
      :max-collapse-tags="2"
      style="width: 240px"
      @update:model-value="onValuesChange"
    >
      <CompatOption
        v-for="val in dimensionValues"
        :key="val"
        :label="val"
        :value="val"
      />
    </CompatSelect>
    <CompatButton
      v-if="dimension || values.length"
      size="small"
      type="info"
      link
      @click="$emit('clear')"
    >{{ t('common.sbi.excel.clearFilter') }}</CompatButton>
    <span v-if="values.length" class="filter-count-badge">
      {{ t('common.sbi.excel.filteredCount', { count: values.length }) }}
    </span>
    <span v-if="filteredRowCount > 0" class="filter-count-badge filter-data-badge">
      {{ t('common.sbi.excel.filteredRows', { filtered: filteredRowCount, total: totalRowCount }) }}
    </span>
  </div>
</template>

<script setup lang="ts">
import { CompatButton, CompatIcon, CompatOption, CompatSelect } from '@/components/compat';
import { useT } from '@/i18n-pilot/useT';

const { t } = useT();

defineProps<{
  dimension: string;
  values: string[];
  availableDimensions: string[];
  dimensionValues: string[];
  filteredRowCount: number;
  totalRowCount: number;
}>();

const emit = defineEmits<{
  (e: 'update:dimension', value: string): void;
  (e: 'update:values', value: string[]): void;
  (e: 'dimension-change'): void;
  (e: 'apply'): void;
  (e: 'clear'): void;
}>();

const onDimensionChange = (v: string) => {
  emit('update:dimension', v);
  // Mirror original handleGlobalFilterChange: clear values + parent resets filtered state
  emit('update:values', []);
  emit('dimension-change');
};

const onValuesChange = (v: string[]) => {
  emit('update:values', v);
  emit('apply');
};
</script>
