<!--
  IndicatorCreateDialog — 新建指标对话框 (写入 backend POST /canvas-indicators)。
-->
<template>
  <CompatDialog
    v-model="visible"
    title="新建指标"
    width="640px"
    :close-on-click-modal="false"
    @close="onClose"
  >
    <CompatForm ref="formRef" :model="form" :rules="rules" label-width="100px">
      <CompatFormItem label="编码" prop="code" required>
        <CompatInput
          v-model="form.code"
          placeholder="例: FACTORY_YIELD_RATE (大写下划线)"
          maxlength="100"
        />
      </CompatFormItem>
      <CompatFormItem label="名称" prop="name" required>
        <CompatInput v-model="form.name" placeholder="中文名" maxlength="200" />
      </CompatFormItem>
      <CompatFormItem label="分类" prop="category" required>
        <CompatSelect v-model="form.category" style="width: 100%">
          <CompatOption
            v-for="c in INDICATOR_CATEGORIES"
            :key="c"
            :label="INDICATOR_CATEGORY_LABELS[c]"
            :value="c"
          />
        </CompatSelect>
      </CompatFormItem>
      <CompatFormItem label="单位">
        <CompatInput v-model="form.unit" placeholder="例: %, 元, 次/天" maxlength="30" />
      </CompatFormItem>
      <CompatFormItem label="计算策略">
        <CompatRadioGroup v-model="form.computeStrategy">
          <CompatRadio value="REALTIME">{{ COMPUTE_STRATEGY_LABELS.REALTIME }}</CompatRadio>
          <CompatRadio value="CACHED">{{ COMPUTE_STRATEGY_LABELS.CACHED }}</CompatRadio>
          <CompatRadio value="PRECOMPUTED">{{ COMPUTE_STRATEGY_LABELS.PRECOMPUTED }}</CompatRadio>
        </CompatRadioGroup>
      </CompatFormItem>
      <CompatFormItem label="缓存 TTL (秒)">
        <CompatInputNumber v-model="form.cacheTtlSeconds" :min="0" :step="60" />
      </CompatFormItem>
      <CompatFormItem label="显示顺序">
        <CompatInputNumber v-model="form.displayOrder" :min="0" :step="10" />
      </CompatFormItem>
      <CompatFormItem label="描述">
        <CompatInput
          v-model="form.description"
          type="textarea"
          :rows="3"
          maxlength="500"
          show-word-limit
        />
      </CompatFormItem>
    </CompatForm>
    <template #footer>
      <CompatButton @click="visible = false">取消</CompatButton>
      <CompatButton type="primary" @click="onSubmit" :loading="submitting">创建</CompatButton>
    </template>
  </CompatDialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  CompatButton,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatRadio,
  CompatRadioGroup,
  CompatSelect,
  type CompatFormInstance,
  type CompatFormRules,
} from '@/components/compat'
import {
  indicatorsApi,
  type Indicator,
  type IndicatorCategory,
  type ComputeStrategy,
  INDICATOR_CATEGORIES,
  INDICATOR_CATEGORY_LABELS,
  COMPUTE_STRATEGY_LABELS,
} from '@/api/canvasIndicators'

interface Props {
  modelValue: boolean
  factoryId: string
}
const props = defineProps<Props>()
const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'created', v: Indicator): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const formRef = ref<CompatFormInstance | null>(null)
const submitting = ref(false)

const form = ref({
  code: '',
  name: '',
  category: 'FACTORY' as IndicatorCategory,
  unit: '',
  computeStrategy: 'CACHED' as ComputeStrategy,
  cacheTtlSeconds: 3600,
  displayOrder: 0,
  description: '',
})

const rules: CompatFormRules = {
  code: [
    { required: true, message: '请填写编码', trigger: 'blur' },
    {
      pattern: /^[A-Z_][A-Z0-9_]*$/,
      message: '编码必须大写字母 + 下划线 (例 FACTORY_YIELD_RATE)',
      trigger: 'blur',
    },
  ],
  name: [{ required: true, message: '请填写名称', trigger: 'blur' }],
  category: [{ required: true, message: '请选择分类', trigger: 'change' }],
}

function onClose() {
  formRef.value?.resetFields()
  form.value = {
    code: '',
    name: '',
    category: 'FACTORY',
    unit: '',
    computeStrategy: 'CACHED',
    cacheTtlSeconds: 3600,
    displayOrder: 0,
    description: '',
  }
}

async function onSubmit() {
  if (!formRef.value) return
  const ok = await formRef.value.validate().catch(() => false)
  if (!ok) return

  submitting.value = true
  try {
    const resp = await indicatorsApi.create(props.factoryId, {
      code: form.value.code.trim(),
      name: form.value.name.trim(),
      category: form.value.category,
      unit: form.value.unit?.trim() || undefined,
      computeStrategy: form.value.computeStrategy,
      cacheTtlSeconds: form.value.cacheTtlSeconds,
      displayOrder: form.value.displayOrder,
      description: form.value.description?.trim() || undefined,
    })
    const created = (resp.data ?? null) as Indicator | null
    if (created) {
      emit('created', created)
    }
  } catch (err) {
    // request.ts 弹错 toast 后, 这里再 console.warn 一次, 不重复 message
    console.warn('create failed', err)
  } finally {
    submitting.value = false
  }
}
</script>
