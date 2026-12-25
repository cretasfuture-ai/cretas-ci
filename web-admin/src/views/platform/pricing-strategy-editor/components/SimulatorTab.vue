<!--
  SimulatorTab.vue — 价格策略模拟器 (preview, 不写日志).

  Per spec §5 + fool-proof Rule 1: 输入场景, 实时显示 finalPrice + appliedStrategies + warnings.
  调用 POST /strategies/simulate.
-->
<template>
  <div class="simulator">
    <CompatRow :gutter="16">
      <CompatCol :span="10">
        <UCard variant="outline" class="input-card">
          <template #header>
            <div class="card-title">输入场景</div>
          </template>
          <CompatForm :model="form" label-width="120px" label-position="left" size="default">
            <CompatFormItem label="商品 ID" required>
              <CompatInput v-model="form.productId" placeholder="必填" />
            </CompatFormItem>
            <CompatFormItem label="数量">
              <CompatInputNumber v-model="form.quantity" :min="1" :step="1" controls-position="right" />
            </CompatFormItem>
            <CompatFormItem label="标价">
              <CompatInputNumber v-model="form.unitPriceList" :min="0" :step="10" :precision="2" controls-position="right" />
              <span class="suffix">元 / 件</span>
            </CompatFormItem>
            <CompatFormItem label="客户 ID">
              <CompatInputNumber v-model="form.customerId" :min="0" :step="1" controls-position="right" placeholder="可选" />
            </CompatFormItem>
            <CompatFormItem label="客户分组">
              <CompatSelect v-model="form.customerGroup" clearable placeholder="可选 (MEMBER 策略需要)" style="width: 100%">
                <CompatOption label="VIP" value="VIP" />
                <CompatOption label="IMPORTANT" value="IMPORTANT" />
                <CompatOption label="NORMAL" value="NORMAL" />
                <CompatOption label="LOW" value="LOW" />
              </CompatSelect>
            </CompatFormItem>
            <CompatFormItem label="商品类目">
              <CompatSelect v-model="form.productCategory" clearable filterable allow-create placeholder="可选 (类目过滤需要)" style="width: 100%">
                <CompatOption label="frozen 冻品" value="frozen" />
                <CompatOption label="deli 熟食" value="deli" />
                <CompatOption label="dry 干货" value="dry" />
              </CompatSelect>
            </CompatFormItem>
            <CompatFormItem label="区域">
              <CompatSelect v-model="form.region" clearable filterable allow-create placeholder="可选" style="width: 100%">
                <CompatOption label="east 华东" value="east" />
                <CompatOption label="south 华南" value="south" />
                <CompatOption label="north 华北" value="north" />
              </CompatSelect>
            </CompatFormItem>
            <CompatFormItem label="成本估算">
              <CompatInputNumber v-model="form.costEstimate" :min="0" :step="1" :precision="2" controls-position="right" placeholder="可选 (触发防呆 warning)" />
              <span class="suffix">元 / 件</span>
              <div class="hint">填入后引擎会检查 final price 是否 &lt; cost, 触发 warning (不阻塞)</div>
            </CompatFormItem>

            <CompatButton type="primary" :loading="loading" @click="onSimulate">
              {{ loading ? '计算中...' : '模拟计算' }}
            </CompatButton>
            <CompatButton @click="onReset">重置</CompatButton>
          </CompatForm>
        </UCard>
      </CompatCol>

      <CompatCol :span="14">
        <UCard variant="outline" class="result-card">
          <template #header>
            <div class="card-title">计算结果</div>
          </template>

          <CompatEmpty v-if="!result && !error" description="填写左侧场景后点击模拟计算" />

          <CompatAlert
            v-if="error"
            :title="error"
            type="error"
            show-icon
            :closable="false"
            style="margin-bottom: 12px"
          />

          <template v-if="result">
            <!-- Price summary -->
            <div class="price-summary">
              <div class="price-row">
                <span class="label">原价 (单价 × 数量)</span>
                <span class="value original">¥{{ result.originalPrice.toFixed(2) }}</span>
              </div>
              <div class="price-row">
                <span class="label">折扣总额</span>
                <span class="value discount">- ¥{{ result.totalDiscount.toFixed(2) }}</span>
              </div>
              <CompatDivider style="margin: 8px 0" />
              <div class="price-row final">
                <span class="label">最终价</span>
                <span class="value final">¥{{ result.finalPrice.toFixed(2) }}</span>
              </div>
              <div class="price-row" v-if="result.originalPrice > 0">
                <span class="label">优惠比例</span>
                <span class="value pct">{{ discountPercent }}%</span>
              </div>
            </div>

            <!-- Warnings (fool-proof) -->
            <div v-if="result.warnings && result.warnings.length" class="warnings-block">
              <CompatAlert
                v-for="(w, idx) in result.warnings"
                :key="idx"
                :title="w"
                type="warning"
                show-icon
                :closable="false"
                style="margin-bottom: 6px"
              />
            </div>

            <!-- Applied strategies -->
            <div class="applied-strategies">
              <div class="block-title">应用的策略 ({{ result.appliedStrategies.length }})</div>
              <CompatEmpty v-if="result.appliedStrategies.length === 0" description="未匹配到任何策略" :image-size="60" />
              <CompatTable v-else :data="result.appliedStrategies" border size="small">
                <CompatTableColumn prop="strategyCode" label="策略代码" />
                <CompatTableColumn prop="strategyType" label="类型" width="120">
                  <template #default="{ row }">
                    <CompatTag size="small">{{ row.strategyType }}</CompatTag>
                  </template>
                </CompatTableColumn>
                <CompatTableColumn label="折扣 (单件)" width="140">
                  <template #default="{ row }">
                    ¥{{ Number(row.discountApplied).toFixed(2) }}
                  </template>
                </CompatTableColumn>
              </CompatTable>
            </div>
          </template>
        </UCard>
      </CompatCol>
    </CompatRow>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed } from 'vue';
import {
  CompatRow,
  CompatCol,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatSelect,
  CompatOption,
  CompatButton,
  CompatEmpty,
  CompatAlert,
  CompatDivider,
  CompatTable,
  CompatTableColumn,
  CompatTag,
} from '@/components/compat';
import { usePlatformBFeedback } from '@/views/platform/platformBFeedback';
import { simulateStrategy, type PricingResult, type SimulateRequest } from '@/api/pricingStrategyApi';

const { notify } = usePlatformBFeedback();

const props = defineProps<{
  factoryId: string;
}>();

const form = reactive<SimulateRequest>({
  productId: '',
  quantity: 1,
  unitPriceList: 100,
  customerId: null,
  customerGroup: null,
  productCategory: null,
  region: null,
  costEstimate: null,
});

const result = ref<PricingResult | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);

const discountPercent = computed(() => {
  if (!result.value || result.value.originalPrice <= 0) return '0.00';
  return ((result.value.totalDiscount / result.value.originalPrice) * 100).toFixed(2);
});

async function onSimulate() {
  if (!form.productId?.trim()) {
    notify.warning('请填写商品 ID');
    return;
  }
  loading.value = true;
  error.value = null;
  try {
    const req: SimulateRequest = {
      productId: form.productId.trim(),
      quantity: form.quantity ?? 1,
      unitPriceList: form.unitPriceList ?? 0,
      customerId: form.customerId || null,
      customerGroup: form.customerGroup || null,
      productCategory: form.productCategory || null,
      region: form.region || null,
      costEstimate: form.costEstimate ?? null,
    };
    result.value = await simulateStrategy(props.factoryId, req);
  } catch (e) {
    error.value = e instanceof Error ? e.message : '模拟计算失败';
    result.value = null;
  } finally {
    loading.value = false;
  }
}

function onReset() {
  form.productId = '';
  form.quantity = 1;
  form.unitPriceList = 100;
  form.customerId = null;
  form.customerGroup = null;
  form.productCategory = null;
  form.region = null;
  form.costEstimate = null;
  result.value = null;
  error.value = null;
}
</script>

<style scoped>
.simulator {
  height: 100%;
  padding: 8px;
}
.card-title {
  font-size: 14px;
  font-weight: 600;
}
.input-card, .result-card {
  height: 100%;
  min-height: 500px;
}
.hint {
  font-size: 11px;
  color: var(--cs-muted);
  margin-top: 2px;
}
.suffix {
  margin-left: 6px;
  font-size: 12px;
  color: var(--cs-muted);
}
.price-summary {
  background: var(--cs-surface-subtle);
  padding: 12px 16px;
  border-radius: 6px;
  margin-bottom: 12px;
}
.price-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  padding: 4px 0;
  font-size: 14px;
}
.price-row .label { color: var(--cs-muted); }
.price-row .value { font-weight: 600; }
.price-row .value.original { color: var(--cs-text); }
.price-row .value.discount { color: var(--cs-warning); }
.price-row.final { font-size: 16px; }
.price-row .value.final { color: var(--cs-success); font-size: 20px; }
.price-row .value.pct { color: var(--cs-primary); }
.warnings-block {
  margin: 12px 0;
}
.applied-strategies {
  margin-top: 16px;
}
.block-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--cs-text);
  margin-bottom: 8px;
}
</style>
