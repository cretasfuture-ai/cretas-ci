<template>
  <Transition name="fade">
    <div v-show="visible" class="explore-panel">
      <div class="explore-panel-left">
        <div class="explore-section-title">可用维度</div>
        <div class="dimension-list available">
          <div v-for="dim in availableDimensions" :key="dim" class="dimension-chip"
               @click="$emit('add', dim)">
            <CompatIcon icon="i-lucide-plus" />
            {{ dim }}
            <span class="dim-count">{{ getDimensionValueCount(dim) }}</span>
          </div>
          <div v-if="availableDimensions.length === 0" class="explore-empty">
            所有维度已选择
          </div>
        </div>
      </div>
      <div class="explore-panel-right">
        <div class="explore-section-title">已选维度 (上下排序)</div>
        <div class="dimension-list selected">
          <div v-for="(dim, idx) in selectedDimensions" :key="dim" class="dimension-chip active">
            <div class="dim-header">
              <CompatIcon class="drag-handle" icon="i-lucide-grip-vertical" />
              <span>{{ dim }}</span>
              <div class="dim-actions">
                <CompatButton size="small" icon="i-lucide-arrow-up" circle text :disabled="idx === 0" @click="$emit('move', idx, -1)" />
                <CompatButton size="small" icon="i-lucide-arrow-down" circle text :disabled="idx === selectedDimensions.length - 1" @click="$emit('move', idx, 1)" />
                <CompatButton size="small" icon="i-lucide-x" circle text type="danger" @click="$emit('remove', idx)" />
              </div>
            </div>
            <div class="dim-values">
              <CompatCheckboxGroup :model-value="filters[dim] || []" @update:model-value="(v: unknown) => onFilterChange(dim, v as string[])">
                <CompatCheckbox v-for="val in getDimensionValuesPreview(dim)" :key="val" :label="val" :value="val" />
              </CompatCheckboxGroup>
              <span v-if="getDimensionValueCount(dim) > 20" class="dim-more">
                +{{ getDimensionValueCount(dim) - 20 }} 更多
              </span>
            </div>
          </div>
          <div v-if="!selectedDimensions.length" class="explore-empty">
            点击左侧维度添加到分析
          </div>
        </div>
        <div v-if="selectedDimensions.length" class="explore-actions">
          <CompatButton size="small" type="primary" @click="$emit('apply')">应用筛选</CompatButton>
          <CompatButton size="small" @click="$emit('clear')">清除</CompatButton>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script setup lang="ts">
import {
  CompatButton,
  CompatCheckbox,
  CompatCheckboxGroup,
  CompatIcon,
} from '@/components/compat';

const props = defineProps<{
  visible: boolean;
  availableDimensions: string[];
  selectedDimensions: string[];
  filters: Record<string, string[]>;
  /** Returns top 20 values for a given dimension. */
  getDimensionValuesPreview: (dim: string) => string[];
  /** Returns the FULL count of values (not capped at 20). */
  getDimensionValueCount: (dim: string) => number;
}>();

const emit = defineEmits<{
  (e: 'add', dim: string): void;
  (e: 'remove', index: number): void;
  (e: 'move', index: number, delta: -1 | 1): void;
  (e: 'apply'): void;
  (e: 'clear'): void;
  (e: 'filter-change', dim: string, values: string[]): void;
}>();

const onFilterChange = (dim: string, values: string[]) => {
  emit('filter-change', dim, values);
};
</script>
