<script setup lang="ts">
import { useT } from '@/i18n-pilot/useT';

const { t } = useT();
import { computed, defineAsyncComponent } from 'vue';
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router';
import { productionTabs } from '@/router/smartBiSources';
import { useAuthStore } from '@/store/modules/auth';
import { usePermissionStore } from '@/store/modules/permission';
import { allowsYieldCost } from '@/router/guards';
import { canSeeFactoryTypeGatedTabs, canSeeProductionDataAnalysis } from '@/views/production/productionAnalysisTab';
import type { FixedBiModule } from './blacklakeFixedBi';
import FixedBiSourcePage from './FixedBiSourcePage.vue';
import PageAiChatHost from './components/analysis/PageAiChatHost.vue';
import { useSmartBiSections } from './useSmartBiSections';
import { CompatButton, CompatEmpty } from '@/components/compat';

const ProductionAnalysis = defineAsyncComponent(() => import('@/views/production-analytics/ProductionAnalysis.vue'));
const native = {
  'data-analysis': ProductionAnalysis,
  'workshop-report': defineAsyncComponent(() => import('@/views/analytics/production-report/index.vue')),
  'bom-achievement': defineAsyncComponent(() => import('@/views/production/BomAchievementView.vue')),
  'process-io': defineAsyncComponent(() => import('@/views/production/ProcessIOComparison.vue')),
  'labor-efficiency': defineAsyncComponent(() => import('@/views/production/labor-efficiency/index.vue')),
  'analytics-efficiency': defineAsyncComponent(() => import('@/views/production-analytics/EfficiencyAnalysis.vue')),
  'cost-summary': defineAsyncComponent(() => import('@/views/production-analytics/M67CostSummary.vue')),
  'factory-cost': defineAsyncComponent(() => import('@/views/production-analytics/FactoryCostAnalysis.vue')),
  'yield-cost': defineAsyncComponent(() => import('@/views/production-analytics/M67YieldCost.vue')),
  'cost-variance': defineAsyncComponent(() => import('@/views/finance/cost-variance/index.vue')),
  'cost-exceptions': defineAsyncComponent(() => import('@/views/finance/cost-deviation-cases/index.vue')),
};
const ProductCostByProduct = defineAsyncComponent(() => import('@/views/production-analytics/ProductCostByProduct.vue'));
const QualityResults = defineAsyncComponent(() => import('@/views/quality/inspections/list.vue'));
const modules: Record<keyof typeof native | 'quality', FixedBiModule> = {
  'data-analysis': 'production', 'workshop-report': 'workshop', 'bom-achievement': 'bom',
  'process-io': 'process', quality: 'quality', 'labor-efficiency': 'labor', 'analytics-efficiency': 'labor', 'cost-summary': 'cost',
  'factory-cost': 'cost', 'yield-cost': 'cost', 'cost-variance': 'costVariance', 'cost-exceptions': 'costExceptions',
};

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const permissions = usePermissionStore();
const canSeeSource = useSmartBiSections();
function canSee(key: Parameters<typeof canSeeSource>[0]) {
  if (key === 'yield-cost' && (auth.factoryType === 'RESTAURANT'
      || !allowsYieldCost(auth.factoryType, permissions.canViewPrice))) return false;
  return canSeeSource(key);
}
const legacySectionsAllowed = computed(() => canSeeFactoryTypeGatedTabs(auth.factoryType));
type ProductionTab = (typeof productionTabs)[number]['key'];
type ProductionSection = keyof typeof native | 'quality' | 'cost-by-product';
const tabSections: Partial<Record<ProductionTab, readonly ProductionSection[]>> = {
  'cost-summary': ['cost-summary', 'factory-cost', 'cost-by-product', 'yield-cost'],
  'labor-efficiency': ['labor-efficiency', 'analytics-efficiency'],
};
const tabs = computed(() => productionTabs.flatMap(tab => {
  const defaultSection = (tabSections[tab.key] ?? [tab.key]).find(canSee);
  return defaultSection ? [{ ...tab, defaultSection }] : [];
}));
const activeTab = computed(() => tabs.value.find(tab => tab.key === route.query.tab) ?? tabs.value[0]);
const active = computed(() => activeTab.value?.key);
const section = computed(() => {
  if (active.value === 'data-analysis' && route.query.section === 'workshop-report') return 'workshop-report';
  if (active.value === 'cost-summary' && route.query.section === 'yield-cost') return 'yield-cost';
  if (active.value === 'cost-summary' && (route.query.section === 'factory-cost' || route.query.section === 'cost-by-product')) return route.query.section;
  if (active.value === 'labor-efficiency' && route.query.section === 'analytics-efficiency') return 'analytics-efficiency';
  return activeTab.value?.defaultSection;
});
const showSection = computed(() => {
  if (section.value === 'workshop-report') {
    return legacySectionsAllowed.value && canSee(section.value);
  }
  return !!section.value && canSee(section.value);
});

function select(tab: string, section?: string) {
  const query: LocationQueryRaw = { ...route.query, tab, section };
  void router.replace({ query, hash: route.hash });
}
</script>

<template>
  <div>
    <header class="pc-header">
      <div class="pc-primary">
        <h1 class="pc-title">{{ t('nav.menu.smartbi_production_cost') }}</h1>
        <div class="pc-groups">
          <nav v-for="group in (['production', 'cost'] as const)" :key="group" class="bi-tab-group">
            <strong>{{ group === 'production' ? t('common.smartBiNav.production') : t('common.smartBiNav.cost') }}</strong>
            <CompatButton v-for="tab in tabs.filter(tab => tab.group === group)" :key="tab.key" size="small"
              :type="active === tab.key ? 'primary' : 'default'" :aria-current="active === tab.key ? 'page' : undefined"
              @click="select(tab.key, tab.defaultSection === tab.key ? undefined : tab.defaultSection)">{{ t(tab.titleKey) }}</CompatButton>
          </nav>
        </div>
      </div>
      <nav v-if="active === 'data-analysis' && legacySectionsAllowed && canSee('workshop-report')" class="bi-tab-group pc-subnav">
        <CompatButton size="small" :type="section === 'data-analysis' ? 'primary' : 'default'" @click="select(active)">{{ t('common.smartBiNav.productionAnalysis') }}</CompatButton>
        <CompatButton size="small" :type="section === 'workshop-report' ? 'primary' : 'default'" @click="select(active, 'workshop-report')">{{ t('common.smartBiNav.workshopReport') }}</CompatButton>
      </nav>
      <nav v-if="active === 'labor-efficiency' && canSee('analytics-efficiency')" class="bi-tab-group pc-subnav">
        <CompatButton v-if="canSee('labor-efficiency')" size="small" :type="section === 'labor-efficiency' ? 'primary' : 'default'" @click="select(active)">{{ t('common.smartBiNav.laborEfficiency') }}</CompatButton>
        <CompatButton size="small" :type="section === 'analytics-efficiency' ? 'primary' : 'default'" @click="select(active, 'analytics-efficiency')">{{ t('common.blacklakeFixed.module.labor') }}</CompatButton>
      </nav>
      <nav v-if="active === 'cost-summary'" class="bi-tab-group pc-subnav">
        <CompatButton v-if="canSee('cost-summary')" size="small" :type="section === 'cost-summary' ? 'primary' : 'default'" @click="select(active)">{{ t('common.smartBiNav.costSummary') }}</CompatButton>
        <CompatButton v-if="canSee('factory-cost')" size="small" :type="section === 'factory-cost' ? 'primary' : 'default'" @click="select(active, 'factory-cost')">{{ t('common.smartBiNav.costAnalysis') }}</CompatButton>
        <CompatButton v-if="canSee('cost-by-product')" size="small" :type="section === 'cost-by-product' ? 'primary' : 'default'" @click="select(active, 'cost-by-product')">{{ t('nav.menu.cost_by_product') }}</CompatButton>
        <CompatButton v-if="canSee('yield-cost')" size="small" :type="section === 'yield-cost' ? 'primary' : 'default'" @click="select(active, 'yield-cost')">{{ t('common.smartBiNav.outboundCosting') }}</CompatButton>
      </nav>
    </header>
    <PageAiChatHost v-if="section === 'cost-by-product' && showSection"><ProductCostByProduct /></PageAiChatHost>
    <FixedBiSourcePage v-else-if="section && section !== 'cost-by-product' && showSection" v-slot="{ hasExternalSource }" :page="modules[section]">
      <QualityResults v-if="section === 'quality'" analysis-only />
      <CompatEmpty v-else-if="section === 'data-analysis' && !canSeeProductionDataAnalysis(auth.factoryType, hasExternalSource)"
        :description="t('common.smartBiNav.missingExternalSource')" />
      <component v-else :is="native[section]" />
    </FixedBiSourcePage>
    <CompatEmpty v-else :description="t('common.smartBiNav.unavailableSource')" />
  </div>
</template>

<style scoped>
.pc-header {
  display: grid;
  gap: 8px;
  padding: 10px 14px;
  margin-bottom: 10px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
}
.pc-primary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
}
.pc-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: #0f172a;
  white-space: nowrap;
}
.pc-groups {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  flex: 1;
  min-width: 0;
}
.bi-tab-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-block: 0;
  padding: 3px 6px 3px 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
}
.bi-tab-group strong {
  font-size: 12px;
  color: #64748b;
  white-space: nowrap;
  margin-inline-end: 2px;
}
.pc-subnav {
  gap: 6px;
  margin: 0;
  padding: 8px 0 0;
  background: transparent;
  border: 0;
  border-top: 1px solid #f1f5f9;
  border-radius: 0;
}
</style>
