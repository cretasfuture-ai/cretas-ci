<script setup lang="ts">
import { useT } from '@/i18n-pilot/useT';
import { Calendar } from '@element-plus/icons-vue';
import CompatEmpty from '@/components/compat/CompatEmpty.vue';
import CompatIcon from '@/components/compat/CompatIcon.vue';

const { t: localize } = useT();

/**
 * U-VIEW-1 — calendar view placeholder. Full impl Sprint 5.
 */
</script>

<template>
  <CompatEmpty :description="localize('common.calendarplaceholder.description_3ca559709575')" :image-size="120">
    <template #image>
      <CompatIcon :size="64" color="var(--el-text-color-placeholder)">
        <Calendar />
      </CompatIcon>
    </template>
  </CompatEmpty>
</template>
