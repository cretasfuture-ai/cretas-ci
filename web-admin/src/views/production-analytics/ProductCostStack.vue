<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import echarts from '@/utils/echarts';
import { COST_CATEGORY_COLORS, fmtMoney } from './costAnalysisFormat';
import type { ProductBar } from './productCostBars';

const props = defineProps<{ bars: ProductBar[]; categories: string[] }>();
const container = ref<HTMLDivElement>();
const colors = Object.values(COST_CATEGORY_COLORS);
let chart: echarts.ECharts | undefined;
let observer: ResizeObserver | undefined;

function render() {
  if (!container.value || !container.value.clientWidth) return;
  chart ??= echarts.init(container.value, 'cretas');
  const narrow = container.value.clientWidth < 500;
  chart.setOption({
    tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' },
      valueFormatter: (v: number) => '¥' + fmtMoney(v) },
    legend: { type: 'scroll', bottom: 0, itemWidth: narrow ? 12 : 24, itemGap: narrow ? 6 : 10 },
    grid: { top: 10, left: 4, right: 28, bottom: 42, containLabel: true },
    xAxis: { type: 'value', splitNumber: narrow ? 2 : 4,
      axisLabel: { hideOverlap: true, formatter: (v: number) => '¥' + fmtMoney(v, 0) } },
    yAxis: { type: 'category', inverse: true, data: props.bars.map(b => b.label),
      axisLabel: { interval: 0, width: narrow ? 88 : 180, overflow: 'truncate' } },
    series: props.categories.map((name, i) => ({
      type: 'bar', stack: 'cost', name, barMaxWidth: 24,
      itemStyle: { color: colors[i] }, data: props.bars.map(b => b.values[i]),
    })),
  }, true);
}

function resize() {
  chart?.resize();
  render();
}

watch(() => [props.bars, props.categories], render, { flush: 'post' });
onMounted(() => {
  render();
  window.addEventListener('resize', resize);
  if (typeof ResizeObserver !== 'undefined' && container.value) {
    observer = new ResizeObserver(resize);
    observer.observe(container.value);
  }
});
onBeforeUnmount(() => {
  window.removeEventListener('resize', resize);
  observer?.disconnect();
  chart?.dispose();
});
</script>

<template>
  <div ref="container" class="product-cost-stack" :style="{ height: Math.max(180, bars.length * 32 + 80) + 'px' }" />
</template>

<style scoped>
.product-cost-stack { width: 100%; min-width: 0; }
</style>
