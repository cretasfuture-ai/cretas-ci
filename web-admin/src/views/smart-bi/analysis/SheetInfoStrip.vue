<template>
  <div class="sheet-info">
    <CompatDescriptions :column="3" border>
      <CompatDescriptionsItem :label="t('common.sbi.excel.dataType')">
        <CompatTag>{{ dataTypeLabel }}</CompatTag>
      </CompatDescriptionsItem>
      <CompatDescriptionsItem :label="t('common.sbi.excel.recommendedChart')">
        <CompatTag v-if="chartNotice" type="info">{{ chartNotice }}</CompatTag>
        <CompatTag v-else type="success">{{ chartTypeLabel }}</CompatTag>
      </CompatDescriptionsItem>
      <CompatDescriptionsItem :label="t('common.sbi.excel.savedRows')">
        {{ savedRows }}
      </CompatDescriptionsItem>
    </CompatDescriptions>

    <!-- 显示编制说明（如有） -->
    <CompatAlert
      v-if="description"
      :title="t('common.sbi.excel.compileNotes')"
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
import { useT } from '@/i18n-pilot/useT';

const { t } = useT();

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
    : t('common.sbi.excel.generalData')
);

const chartTypeLabel = computed(() =>
  props.recommendedChartType && props.recommendedChartType !== 'N/A'
    ? props.recommendedChartType
    : t('common.sbi.excel.autoRecommend')
);
</script>
