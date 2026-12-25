<script setup lang="ts">
import { ref, watch } from 'vue';
import { useSalesFeedback } from '@/views/sales/salesFeedback';
import {
  CompatButton,
  CompatDatePicker,
  CompatDialog,
  CompatForm,
  CompatFormItem,
  CompatInput,
  type CompatFormInstance,
  type CompatFormRules,
} from '@/components/compat';
import { createTrackingRecord, type CreateTrackingRecordRequest } from '@/api/customerTracking';

const props = defineProps<{
  modelValue: boolean;
  factoryId: string;
  initialCustomerId?: string;
}>();

const emit = defineEmits<{
  (e: 'update:modelValue', open: boolean): void;
  (e: 'created'): void;
}>();

const { notify } = useSalesFeedback();
const formRef = ref<CompatFormInstance>();
const form = ref<CreateTrackingRecordRequest>({
  customerId: '',
  recordTime: undefined,
  recorderName: '',
  recorderId: undefined,
  content: '',
  contactPerson: '',
  contactPhone: '',
  address: '',
  remark: '',
});
const submitting = ref(false);

const rules: CompatFormRules = {
  customerId: [{ required: true, message: '请输入客户 ID', trigger: 'blur' }],
  content: [{ required: true, message: '请填写跟踪内容', trigger: 'blur' }],
};

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      form.value = {
        customerId: props.initialCustomerId || '',
        recordTime: undefined,
        recorderName: '',
        recorderId: undefined,
        content: '',
        contactPerson: '',
        contactPhone: '',
        address: '',
        remark: '',
      };
    }
  }
);

async function handleSubmit(): Promise<void> {
  if (!formRef.value) return;
  await formRef.value.validate(async (valid) => {
    if (!valid) return;
    submitting.value = true;
    try {
      await createTrackingRecord(props.factoryId, form.value);
      notify.success('已创建跟踪记录');
      emit('created');
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : '创建失败';
      notify.error(msg);
    } finally {
      submitting.value = false;
    }
  });
}

function close(): void {
  if (submitting.value) return;
  emit('update:modelValue', false);
}
</script>

<template>
  <CompatDialog
    :model-value="modelValue"
    title="新建客户跟踪记录"
    width="560px"
    :close-on-click-modal="false"
    @update:model-value="close"
  >
    <CompatForm ref="formRef" :model="form" :rules="rules" label-width="100px">
      <CompatFormItem label="客户 ID" prop="customerId">
        <CompatInput v-model="form.customerId" placeholder="客户唯一 ID" />
      </CompatFormItem>
      <CompatFormItem label="跟踪时间">
        <CompatDatePicker
          v-model="form.recordTime"
          type="datetime"
          placeholder="默认当前时间"
          value-format="YYYY-MM-DDTHH:mm:ss"
          style="width: 100%"
        />
      </CompatFormItem>
      <CompatFormItem label="记录人">
        <CompatInput v-model="form.recorderName" placeholder="记录人姓名" />
      </CompatFormItem>
      <CompatFormItem label="联系人">
        <CompatInput v-model="form.contactPerson" />
      </CompatFormItem>
      <CompatFormItem label="联系电话">
        <CompatInput v-model="form.contactPhone" />
      </CompatFormItem>
      <CompatFormItem label="地址">
        <CompatInput v-model="form.address" />
      </CompatFormItem>
      <CompatFormItem label="跟踪内容" prop="content">
        <CompatInput v-model="form.content" type="textarea" :rows="4" placeholder="拜访 / 电话 / 沟通内容..." />
      </CompatFormItem>
      <CompatFormItem label="备注">
        <CompatInput v-model="form.remark" type="textarea" :rows="2" />
      </CompatFormItem>
    </CompatForm>
    <template #footer>
      <CompatButton :disabled="submitting" @click="close">取消</CompatButton>
      <CompatButton type="primary" :loading="submitting" @click="handleSubmit">
        创建
      </CompatButton>
    </template>
  </CompatDialog>
</template>
