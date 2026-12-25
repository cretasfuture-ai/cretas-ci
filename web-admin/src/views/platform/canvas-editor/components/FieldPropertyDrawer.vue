<!-- FieldPropertyDrawer.vue — Slide-out drawer for editing all field properties -->
<template>
  <CompatDrawer v-model="visible" :title="'编辑字段: ' + (field?.fieldCode || '')" size="450px">
    <CompatForm v-if="field" label-width="100px" label-position="top">
      <CompatFormItem label="字段代码">
        <CompatInput :model-value="field.fieldCode" disabled />
      </CompatFormItem>
      <CompatFormItem label="显示标签">
        <CompatInput v-model="form.label" />
      </CompatFormItem>
      <CompatFormItem label="字段类型">
        <CompatSelect v-model="form.type" style="width:100%">
          <CompatOption v-for="t in fieldTypes" :key="t" :label="t" :value="t" />
        </CompatSelect>
      </CompatFormItem>
      <CompatDivider>可见性</CompatDivider>
      <CompatFormItem label="列表显示"><CompatSwitch v-model="form.listVisible" /></CompatFormItem>
      <CompatFormItem label="表单显示"><CompatSwitch v-model="form.formVisible" /></CompatFormItem>
      <CompatFormItem label="必填"><CompatSwitch v-model="form.required" /></CompatFormItem>
      <CompatFormItem label="只读"><CompatSwitch v-model="form.readOnly" /></CompatFormItem>
      <CompatDivider>高级</CompatDivider>
      <CompatFormItem label="默认值">
        <CompatInput v-model="form.defaultValue" placeholder="留空则无默认值" />
      </CompatFormItem>
      <CompatFormItem label="依赖字段">
        <CompatInput v-model="form.dependsOn" placeholder="如: status=DRAFT" />
      </CompatFormItem>
      <CompatFormItem label="排序">
        <CompatInputNumber v-model="form.sortOrder" :min="0" />
      </CompatFormItem>
      <CompatFormItem v-if="form.type === 'select'" label="选项列表">
        <CompatInput v-model="optionsText" type="textarea" :rows="3" placeholder="每行一个选项" />
      </CompatFormItem>
    </CompatForm>
    <template #footer>
      <CompatButton @click="visible = false">取消</CompatButton>
      <CompatButton type="primary" @click="save">保存</CompatButton>
    </template>
  </CompatDrawer>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import {
  CompatButton,
  CompatDivider,
  CompatDrawer,
  CompatForm,
  CompatFormItem,
  CompatInput,
  CompatInputNumber,
  CompatOption,
  CompatSelect,
  CompatSwitch,
} from '@/components/compat'
import type { EffectiveField } from '@/types/config'
import { usePlatformAFeedback } from '@/views/platform/platformAFeedback'

const { notify } = usePlatformAFeedback()

const props = defineProps<{ field: EffectiveField | null }>()
const emit = defineEmits<{ save: [field: EffectiveField]; close: [] }>()

const visible = ref(false)
const fieldTypes = ['string', 'textarea', 'decimal', 'integer', 'boolean', 'date', 'datetime', 'select', 'reference', 'json_array', 'line_items']
const form = ref<any>({})
const optionsText = ref('')

watch(() => props.field, (f) => {
  if (f) {
    visible.value = true
    form.value = { ...f }
    optionsText.value = (f.options || []).join('\n')
  }
})

function save() {
  if (form.value.type === 'select') {
    form.value.options = optionsText.value.split('\n').filter(Boolean)
  }
  emit('save', { ...props.field, ...form.value })
  visible.value = false
  notify.success('字段属性已更新')
}
</script>
