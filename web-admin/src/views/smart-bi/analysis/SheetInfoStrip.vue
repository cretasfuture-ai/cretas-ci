<template>
  <div class="sheet-info">
    <CompatDescriptions :column="3" border>
      <CompatDescriptionsItem label="数据类型">
        <CompatTag>{{ dataTypeLabel }}</CompatTag>
      </CompatDescriptionsItem>
      <CompatDescriptionsItem label="推荐图表">
        <CompatTag v-if="chartNotice" type="info">{{ chartNotice }}</CompatTag>
        <CompatTag v-else type="success">{{ chartTypeLabel }}</CompatTag>
      </CompatDescriptionsItem>
      <CompatDescriptionsItem label="保存行数">
        {{ savedRows }}
      </CompatDescriptionsItem>
    </CompatDescriptions>

    <!-- 显示编制说明（如有） -->
    <CompatAlert
      v-if="description"
      title="编制说明"
      type="info"
      :description="description"
      show-icon
      :closable="false"
      style="margin-top: 16px"
    />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { CompatAlert, CompatDescriptions, CompatDescriptionsItem, CompatTag } from '@/components/compat';

const props = defineProps<{
  detectedDataType?: string;
  recommendedChartType?: string;
  chartNotice?: string;
  savedRows: number;
  description: string;
}>();

const dataTypeLabel = computed(() =>
  props.detectedDataType && props.detectedDataType !== 'UNKNOWN'
    ? props.detectedDataType
    : '通用数据'
);

const chartTypeLabel = computed(() =>
  props.recommendedChartType && props.recommendedChartType !== 'N/A'
    ? props.recommendedChartType
    : '自动推荐'
);
</script>
